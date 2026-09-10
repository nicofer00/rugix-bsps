"""Kas-container build execution."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from rugix_bsp.kas.project import generate_kas_config, write_kas_config
from rugix_bsp.layer import REPO_ROOT, assemble_layer
from rugix_bsp.models import Board, FamilyRelease, ResolvedConfig

# In-tree Yocto layers under layers/<name> are staged into the Kas work dir
# when a board repo entry uses path = "meta-<name>" (or the layer directory name).
_LAYERS_DIR = REPO_ROOT / "layers"

_BITBAKE_VAR_RE = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)="(.*)"$')


def parse_bitbake_env(output: str) -> dict[str, str]:
    """Parse `bitbake -e` output into a variable dict."""
    variables: dict[str, str] = {}
    for line in output.splitlines():
        if line.startswith("#"):
            continue
        match = _BITBAKE_VAR_RE.match(line)
        if match:
            variables[match.group(1)] = match.group(2)
    return variables


class KasRunner:
    """Drives a Kas-based Yocto build to produce BSP artifacts.

    Directory layout:
        <work_dir>/
          kas-<board>.yaml
          meta-rugix-bsp/         # Assembled layer (next to kas config)
          build/
            tmp/deploy/images/<machine>
    """

    def __init__(self, board: Board, release: FamilyRelease, work_dir: Path) -> None:
        self.board = board
        self.release = release
        self.work_dir = work_dir.resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self._yocto_vars: dict[str, str] | None = None

    @property
    def kas_config_path(self) -> Path:
        return self.work_dir / f"kas-{self.board.name}.yaml"

    @property
    def kas_lock_path(self) -> Path:
        return self.kas_config_path.with_suffix(".lock.yaml")

    @property
    def build_dir(self) -> Path:
        return self.work_dir / "build"

    @property
    def deploy_dir(self) -> Path:
        return self.build_dir / "tmp" / "deploy" / "images" / self.board.machine

    @property
    def layer_dir(self) -> Path:
        return self.work_dir / "meta-rugix-bsp"

    def _stage_path_repos(self) -> None:
        """Copy in-tree layers referenced by Kas ``path`` repo entries."""
        repos = {
            **self.release.resolve_repos(),
            **self.board.repos_for_release(self.release.name),
        }
        for repo_name, repo_def in repos.items():
            rel_path = repo_def.get("path")
            if not rel_path:
                continue
            # Prefer layers/<board-name>, then layers/<repo-name without meta- prefix>.
            candidates = [
                _LAYERS_DIR / self.board.name,
                _LAYERS_DIR / repo_name.removeprefix("meta-"),
                _LAYERS_DIR / repo_name,
            ]
            src = next((p for p in candidates if p.is_dir()), None)
            if src is None:
                raise FileNotFoundError(
                    f"In-tree layer for path repo '{repo_name}' not found; "
                    f"tried: {', '.join(str(p) for p in candidates)}"
                )
            dest = self.work_dir / rel_path
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(src, dest)

    def generate_config(self) -> Path:
        """Assemble the layer and generate the Kas YAML configuration."""
        assemble_layer(self.board, self.release, self.work_dir)
        self._stage_path_repos()
        config = generate_kas_config(
            self.board,
            self.release,
            meta_rugix_bsp_rel="meta-rugix-bsp",
        )
        return write_kas_config(config, self.kas_config_path)

    def _env(self) -> dict[str, str]:
        env = {**os.environ}
        env["KAS_WORK_DIR"] = str(self.work_dir)
        env["KAS_BUILD_DIR"] = str(self.build_dir)
        distro = (
            self.board.kas_container_distro or self.board.family.kas_container_distro
        )
        env["KAS_CONTAINER_IMAGE_DISTRO"] = distro
        # #region agent log
        try:
            import json
            import time

            _dbg = {
                "sessionId": "3b0a0f",
                "runId": "post-fix",
                "hypothesisId": "F",
                "location": "kas/runner.py:_env",
                "message": "kas env prepared",
                "data": {
                    "euid": os.geteuid(),
                    "user": os.environ.get("USER"),
                    "kas_allow_root": env.get("KAS_ALLOW_ROOT"),
                    "kas_allow_root_in_os_environ": os.environ.get("KAS_ALLOW_ROOT"),
                    "kas_container_engine": env.get("KAS_CONTAINER_ENGINE"),
                    "work_dir": str(self.work_dir),
                },
                "timestamp": int(time.time() * 1000),
            }
            with open(
                "/root/dev/forks/rugix-bsps/.cursor/debug-3b0a0f.log", "a"
            ) as _f:
                _f.write(json.dumps(_dbg) + "\n")
        except Exception:
            pass
        # #endregion
        return env

    def _kas_cmd(self, *args: str) -> list[str]:
        """Build a kas-container argv with verbose logging enabled."""
        cmd = ["kas-container", "--log-level", "debug", *args]
        # #region agent log
        try:
            import json
            import time

            _dbg = {
                "sessionId": "3b0a0f",
                "runId": "post-fix",
                "hypothesisId": "G",
                "location": "kas/runner.py:_kas_cmd",
                "message": "kas command",
                "data": {"cmd": cmd, "euid": os.geteuid()},
                "timestamp": int(time.time() * 1000),
            }
            with open(
                "/root/dev/forks/rugix-bsps/.cursor/debug-3b0a0f.log", "a"
            ) as _f:
                _f.write(json.dumps(_dbg) + "\n")
        except Exception:
            pass
        # #endregion
        return cmd

    def dump_yocto_vars(self) -> dict[str, str]:
        """Dump all Yocto variables via `bitbake -e` (cached)."""
        if self._yocto_vars is not None:
            return self._yocto_vars

        config_path = self.generate_config()
        print(f"Dumping Yocto variables for {self.board.name}...")
        result = subprocess.run(
            self._kas_cmd(
                "shell",
                str(config_path),
                "-c",
                "bitbake -e virtual/kernel",
            ),
            capture_output=True,
            text=True,
            check=True,
            env=self._env(),
        )
        self._yocto_vars = parse_bitbake_env(result.stdout)
        return self._yocto_vars

    def resolve(self) -> ResolvedConfig:
        """Resolve build-output-dependent config from Yocto variables."""
        return self.board.family.resolve(self.dump_yocto_vars())

    def lock(self) -> Path:
        """Generate the Kas lockfile with exact commit hashes."""
        config_path = self.generate_config()
        subprocess.run(
            self._kas_cmd("lock", str(config_path)),
            check=True,
            env=self._env(),
        )
        return self.kas_lock_path

    def build(self) -> Path:
        """Run the full Yocto build and return the deploy directory."""
        config_path = self.generate_config()
        print(f"Generating Kas lockfile for {self.board.name}...")
        # #region agent log
        try:
            import json
            import shutil as _shutil
            import time

            _dbg = {
                "sessionId": "3b0a0f",
                "runId": "post-fix",
                "hypothesisId": "C",
                "location": "kas/runner.py:build",
                "message": "about to kas-container lock",
                "data": {
                    "config_path": str(config_path),
                    "kas_container_path": _shutil.which("kas-container"),
                    "euid": os.geteuid(),
                    "machine_conf": (
                        self.work_dir
                        / "meta-debix-model-c"
                        / "conf"
                        / "machine"
                        / "imx93-debix-model-c.conf"
                    ).read_text()
                    if (self.work_dir / "meta-debix-model-c").exists()
                    else None,
                },
                "timestamp": int(time.time() * 1000),
            }
            with open(
                "/root/dev/forks/rugix-bsps/.cursor/debug-3b0a0f.log", "a"
            ) as _f:
                _f.write(json.dumps(_dbg) + "\n")
        except Exception:
            pass
        # #endregion
        # Stream lock output so progress is visible (do not capture).
        lock_result = subprocess.run(
            self._kas_cmd("lock", str(config_path)),
            check=False,
            env=self._env(),
        )
        # #region agent log
        try:
            import json
            import time

            _dbg = {
                "sessionId": "3b0a0f",
                "runId": "post-fix",
                "hypothesisId": "H",
                "location": "kas/runner.py:build:lock",
                "message": "kas-container lock finished",
                "data": {"returncode": lock_result.returncode},
                "timestamp": int(time.time() * 1000),
            }
            with open(
                "/root/dev/forks/rugix-bsps/.cursor/debug-3b0a0f.log", "a"
            ) as _f:
                _f.write(json.dumps(_dbg) + "\n")
        except Exception:
            pass
        # #endregion
        if lock_result.returncode != 0:
            raise subprocess.CalledProcessError(
                lock_result.returncode,
                lock_result.args,
            )
        print(f"Building {self.board.name}...")
        build_result = subprocess.run(
            self._kas_cmd("build", str(config_path)),
            check=False,
            env=self._env(),
        )
        # #region agent log
        try:
            import json
            import time

            _dbg = {
                "sessionId": "3b0a0f",
                "runId": "post-fix",
                "hypothesisId": "H",
                "location": "kas/runner.py:build:build",
                "message": "kas-container build finished",
                "data": {
                    "returncode": build_result.returncode,
                    "deploy_exists": self.deploy_dir.is_dir(),
                },
                "timestamp": int(time.time() * 1000),
            }
            with open(
                "/root/dev/forks/rugix-bsps/.cursor/debug-3b0a0f.log", "a"
            ) as _f:
                _f.write(json.dumps(_dbg) + "\n")
        except Exception:
            pass
        # #endregion
        if build_result.returncode != 0:
            raise subprocess.CalledProcessError(
                build_result.returncode,
                build_result.args,
            )
        return self.deploy_dir

"""Tests for the Jetson Orin boot-flow BSP variants (grub / nvbootctrl).

Run: uv run --group dev --with pytest pytest tests/ -v
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import tomllib
from pathlib import Path

import pytest

from rugix_bsp import extract
from rugix_bsp.families import nvidia_jetson
from rugix_bsp.hashing import _board_canonical
from rugix_bsp.kas.project import generate_kas_config
from rugix_bsp.layer import assemble_layer, family_dir
from rugix_bsp.models import Board, ResolvedConfig
from rugix_bsp.registry import discover_all

FAMILY_DIR = Path(nvidia_jetson.__file__).resolve().parent
CONTROLLER = FAMILY_DIR / "files" / "nvboot" / "nvbootctrl-flow"
ESP = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"


def _board(name: str) -> Board:
    boards = {b.name: b for b in discover_all()}
    return boards[name]


def _release(board: Board):
    return board.family.releases["r36.5.2"]


# --- discovery and the unchanged base board ---------------------------------


def test_variant_boards_are_discovered():
    names = {b.name for b in discover_all()}
    assert {
        "jetson-orin-nano-devkit",
        "jetson-orin-nano-devkit-grub",
        "jetson-orin-nano-devkit-nvboot",
    } <= names


def test_base_board_is_unchanged():
    base = _board("jetson-orin-nano-devkit")
    assert base.boot_flow is None
    assert base.extra_kas_targets == []
    assert base.kernel_fragments == []
    assert base.layer_overlay is None
    resolved = base.family.resolve_for_board(base, {})
    assert resolved == base.family.resolve({})
    assert resolved.boot_flow == "uboot"
    assert resolved.system_toml == ""
    config = generate_kas_config(base, _release(base))
    assert config["target"] == ["virtual/kernel"]
    canonical = json.loads(_board_canonical(base, _release(base)))
    assert not {"boot_flow", "extra_kas_targets", "kernel_fragments"} & set(canonical)


def test_base_board_layer_has_no_overlay(tmp_path):
    base = _board("jetson-orin-nano-devkit")
    layer = assemble_layer(base, _release(base), tmp_path)
    bbappend = (layer / "recipes-kernel/linux/linux-jammy-nvidia-tegra_%.bbappend").read_text()
    assert 'SRC_URI:append = " file://rugix.cfg"' in bbappend
    assert not (layer / "recipes-kernel/nvidia-kernel-oot").exists()


@pytest.mark.parametrize("name", ["jetson-orin-nano-devkit-grub", "jetson-orin-nano-devkit-nvboot"])
def test_variant_layer_and_kas_config(tmp_path, name):
    board = _board(name)
    layer = assemble_layer(board, _release(board), tmp_path)
    bbappend = (layer / "recipes-kernel/linux/linux-jammy-nvidia-tegra_%.bbappend").read_text()
    assert "file://rugix.cfg file://tegra-rugix-boot.cfg" in bbappend
    assert (layer / "recipes-kernel/linux/files/tegra-rugix-boot.cfg").is_file()
    assert (layer / "recipes-kernel/nvidia-kernel-oot/nvidia-kernel-oot_%.bbappend").is_file()
    targets = generate_kas_config(board, _release(board))["target"]
    assert targets[0] == "virtual/kernel"
    assert {"virtual/dtb", "nvidia-kernel-oot", "tegra-firmware"} <= set(targets)
    canonical = json.loads(_board_canonical(board, _release(board)))
    assert canonical["boot_flow"] == board.boot_flow


# --- resolved configs --------------------------------------------------------


def _resolve(name: str) -> ResolvedConfig:
    board = _board(name)
    return board.family.resolve_for_board(board, {})


def test_grub_variant_config():
    resolved = _resolve("jetson-orin-nano-devkit-grub")
    assert resolved.boot_flow == "grub"
    system = tomllib.loads(resolved.system_toml)
    assert system["boot-flow"] == {"type": "grub"}
    assert system["slots"]["system-b"]["partition"] == 5
    bootstrapping = tomllib.loads(resolved.bootstrapping_toml)
    parts = bootstrapping["layout"]["partitions"]
    assert [p["name"] for p in parts] == ["config", "boot-a", "boot-b", "system-a", "system-b", "data"]
    assert parts[0]["type"] == ESP
    assert resolved.disk_layout.partitions[0].type_uuid == ESP
    assert set(resolved.remote_files) == {
        "roots/config/EFI/BOOT/BOOTAA64.efi",
        "roots/config/rugpi/grub.cfg",
    }
    for src in resolved.family_files.values():
        assert (FAMILY_DIR / src).is_file()


def test_grub_env_matches_rugix_format():
    files = nvidia_jetson._grub_config_files()
    for name in ("primary", "secondary"):
        env = files[f"roots/config/rugpi/{name}.grubenv"]
        assert len(env) == 1024
        assert env.startswith("# GRUB Environment Block\n")
        assert "\nrugpi_bootpart=2\n" in env
        digest = hashlib.sha1(env.encode()).hexdigest()
        assert files[f"roots/config/rugpi/{name}.grubenv.sha1"] == f"{digest}  /rugpi/{name}.grubenv"
    assert "rugpi_boot_spare=false" in files["roots/config/rugpi/boot_spare.grubenv"]


@pytest.mark.skipif(shutil.which("grub-editenv") is None, reason="grub-editenv not installed")
def test_grub_env_readable_by_grub_editenv(tmp_path):
    env = tmp_path / "primary.grubenv"
    env.write_text(nvidia_jetson.grubenv({"rugpi_bootpart": "2"}))
    out = subprocess.run(["grub-editenv", str(env), "list"], capture_output=True, text=True)
    assert out.stdout.strip() == "rugpi_bootpart=2"


def test_grub_second_stage_uses_stage_one_partitions():
    cfg = (FAMILY_DIR / "files/grub/boot.grub.cfg").read_text()
    assert "load_env -f /boot.grubenv" in cfg
    assert "(${rugpi_root_device},${rugpi_syspart})" in cfg
    assert "init=/usr/bin/rugix-ctrl" in cfg
    assert nvidia_jetson._ORIN_NANO_DEVKIT_DTB in cfg


def test_nvboot_variant_config():
    resolved = _resolve("jetson-orin-nano-devkit-nvboot")
    assert resolved.boot_flow == "custom"
    system = tomllib.loads(resolved.system_toml)
    assert system["boot-flow"] == {
        "type": "custom",
        "controller": "/usr/lib/rugix/nvbootctrl-flow",
    }
    assert set(system["slots"]) == {"system-a", "system-b"}
    parts = tomllib.loads(resolved.bootstrapping_toml)["layout"]["partitions"]
    # L4TLauncher finds chain A's rootfs as "APP" and chain B's as "APP_b".
    assert [p["name"] for p in parts] == ["config", "APP", "APP_b", "data"]
    assert [p.name for p in resolved.disk_layout.partitions] == ["config", "APP"]
    assert resolved.deploy_files["roots/config/EFI/BOOT/BOOTAA64.efi"] == nvidia_jetson._L4T_LAUNCHER
    assert "roots/system/boot/Image" in resolved.deploy_files
    assert os.access(FAMILY_DIR / "files/nvboot/nvbootctrl-flow", os.X_OK)
    extlinux = (FAMILY_DIR / "files/nvboot/extlinux.conf").read_text()
    assert "root=PARTLABEL=APP " in extlinux
    assert "LINUX /boot/Image" in extlinux


def test_unknown_boot_flow_is_rejected():
    board = _board("jetson-orin-nano-devkit-grub")
    bad = Board(**{**board.__dict__, "boot_flow": "nope"})
    with pytest.raises(ValueError, match="unknown boot-flow"):
        bad.family.resolve_for_board(bad, {})


# --- extraction with a fake deploy directory ---------------------------------


def _tarball(path: Path, members: dict[str, bytes]) -> None:
    with tarfile.open(path, "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(data))


def _fake_deploy(tmp_path: Path) -> Path:
    deploy = tmp_path / "deploy"
    (deploy / "devicetree").mkdir(parents=True)
    (deploy / "Image").write_bytes(b"kernel")
    (deploy / "devicetree" / nvidia_jetson._ORIN_NANO_DEVKIT_DTB).write_bytes(b"dtb")
    (deploy / "rugix-l4t-launcher").mkdir()
    (deploy / "rugix-l4t-launcher" / "BOOTAA64.efi").write_bytes(b"l4tlauncher")
    _tarball(deploy / "rugix-nvidia-kernel-oot.tgz", {"./usr/lib/modules/5.15/updates/nvgpu.ko": b"ko"})
    _tarball(deploy / "rugix-tegra-firmware.tgz", {"./usr/lib/firmware/nvidia/ga10b/x.bin": b"fw"})
    _tarball(deploy / "rugix-nvbootctrl.tgz", {"./usr/sbin/nvbootctrl": b"#!/bin/sh\n"})
    (deploy / "boot.scr").write_bytes(b"uboot")
    return deploy


def _stage(tmp_path: Path, name: str, monkeypatch) -> Path:
    board = _board(name)
    resolved = board.family.resolve_for_board(board, {})
    monkeypatch.setattr(extract, "_download", lambda remote, dest: dest.write_bytes(remote.url.encode()))
    staging = tmp_path / "staging"
    system_root = staging / "roots" / "system"
    system_root.mkdir(parents=True)
    extract._stage_extras(board, resolved, _fake_deploy(tmp_path), staging, system_root)
    return staging


def test_stage_extras_grub(tmp_path, monkeypatch):
    staging = _stage(tmp_path, "jetson-orin-nano-devkit-grub", monkeypatch)
    assert (staging / "roots/config/EFI/BOOT/BOOTAA64.efi").read_bytes().endswith(b"BOOTAA64.efi")
    assert (staging / "roots/config/rugpi/primary.grubenv").stat().st_size == 1024
    assert (staging / "roots/boot/grub.cfg").is_file()
    assert (staging / f"roots/boot/dtbs/{nvidia_jetson._ORIN_NANO_DEVKIT_DTB}").read_bytes() == b"dtb"
    assert (staging / "roots/system/usr/lib/modules/5.15/updates/nvgpu.ko").is_file()
    assert (staging / "roots/system/usr/lib/firmware/nvidia/ga10b/x.bin").is_file()
    assert not (staging / "roots/system/usr/sbin/nvbootctrl").exists()


def test_stage_extras_nvboot(tmp_path, monkeypatch):
    staging = _stage(tmp_path, "jetson-orin-nano-devkit-nvboot", monkeypatch)
    assert (staging / "roots/config/EFI/BOOT/BOOTAA64.efi").read_bytes() == b"l4tlauncher"
    assert (staging / "roots/system/boot/Image").read_bytes() == b"kernel"
    assert (staging / "roots/system/boot/extlinux/extlinux.conf").is_file()
    assert os.access(staging / "roots/system/usr/lib/rugix/nvbootctrl-flow", os.X_OK)
    assert (staging / "roots/system/usr/sbin/nvbootctrl").is_file()
    link = staging / "roots/system/etc/nv_boot_control.conf"
    assert os.readlink(link) == "/run/nv_boot_control/nv_boot_control.conf"
    wants = staging / "roots/system/etc/systemd/system/multi-user.target.wants"
    assert os.readlink(wants / "rugix-nvboot-verify.service").startswith("/usr/lib/systemd/")


def test_staging_path_rejects_escape(tmp_path):
    with pytest.raises(ValueError):
        extract._staging_path(tmp_path, "../outside")


def test_download_verifies_checksum(tmp_path, monkeypatch):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(extract.urllib.request, "urlopen", lambda url, timeout: Response(b"data"))
    good = extract.RemoteFile(url="https://x", sha256=hashlib.sha256(b"data").hexdigest())
    extract._download(good, tmp_path / "ok")
    assert (tmp_path / "ok").read_bytes() == b"data"
    with pytest.raises(ValueError, match="checksum mismatch"):
        extract._download(extract.RemoteFile(url="https://x", sha256="0" * 64), tmp_path / "bad")


def test_family_dir_helper():
    assert family_dir(_board("jetson-orin-nano-devkit-grub")) == FAMILY_DIR


# --- nvbootctrl-flow controller ---------------------------------------------


@pytest.fixture
def controller_env(tmp_path):
    """Fake nvbootctrl (slot state in a file) and efivars for the controller."""
    slot = tmp_path / "slot"
    slot.write_text("0")
    calls = tmp_path / "calls"
    fake = tmp_path / "nvbootctrl"
    fake.write_text(
        "#!/bin/sh\n"
        f'echo "$*" >> "{calls}"\n'
        '[ "$1" = "-t" ] && shift 2\n'
        'case "$1" in\n'
        f'  get-current-slot) cat "{slot}" ;;\n'
        f'  set-active-boot-slot) printf %s "$2" > "{slot}" ;;\n'
        "esac\n"
    )
    fake.chmod(0o755)
    efivars = tmp_path / "efivars"
    efivars.mkdir()
    guid = "781e084c-a330-417c-b678-38e696380cb9"
    (efivars / f"TegraPlatformSpec-{guid}").write_bytes(
        b"\x07\x00\x00\x003767-300-0005-R.1-1-0-jetson-orin-nano-devkit-"
    )
    env = {
        **os.environ,
        "NVBOOTCTRL": str(fake),
        "NV_BOOT_CONTROL_DIR": str(tmp_path / "run"),
        "EFIVARS_DIR": str(efivars),
        "RUGIX_JETSON_STATE": str(tmp_path / "state"),
    }

    def run(*args: str) -> str:
        out = subprocess.run([str(CONTROLLER), *args], env=env, capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        return out.stdout

    return run, slot, calls, tmp_path


def test_controller_try_commit_and_verify(controller_env):
    run, slot, calls, tmp = controller_env
    assert json.loads(run("get_active")) == {"group": "a"}
    # Before any commit the default is the running group.
    assert json.loads(run("get_default")) == {"group": "a"}
    conf = (tmp / "run" / "nv_boot_control.conf").read_text()
    assert "TNSPEC 3767-300-0005-R.1-1-0-jetson-orin-nano-devkit-mmcblk1p1" in conf
    assert "TEGRA_CHIPID 0x23" in conf

    # First boot: committed group recorded, boot marked successful.
    assert run("boot_verify") == ""
    assert (tmp / "state" / "default-group").read_text().strip() == "a"
    assert "mark-boot-successful" in calls.read_text()

    # Update installed to b and tried: default stays a until commit.
    assert json.loads(run("set_try_next", "b")) == {}
    assert slot.read_text() == "1"
    assert json.loads(run("get_active")) == {"group": "b"}
    assert json.loads(run("get_default")) == {"group": "a"}

    # Trial boot is not marked successful (L4TLauncher falls back to a).
    calls.write_text("")
    run("boot_verify")
    assert "mark-boot-successful" not in calls.read_text()

    # Commit makes b the default and marks it successful.
    assert json.loads(run("commit", "b")) == {}
    assert json.loads(run("get_default")) == {"group": "b"}
    assert "mark-boot-successful" in calls.read_text()


def test_controller_mark_bad_and_unknown_ops(controller_env):
    run, _slot, calls, _tmp = controller_env
    assert json.loads(run("mark_bad", "b")) == {}
    assert "-t rootfs set-slot-as-unbootable 1" in calls.read_text()
    assert json.loads(run("capabilities")) == {}
    assert json.loads(run("pre_install", "b")) == {}
    # Optional operations print nothing so rugix-ctrl uses its default.
    assert run("reboot") == ""

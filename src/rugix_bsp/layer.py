"""Yocto layer assembly from components."""

from __future__ import annotations

import importlib
import shutil
from pathlib import Path

from rugix_bsp.models import Board, FamilyRelease

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
LAYERS_COMMON = REPO_ROOT / "layers" / "common"


def family_dir(board: Board) -> Path:
    """Resolve the family package directory on disk."""
    module_name = f"rugix_bsp.families.{board.family.name.replace('-', '_')}"
    module = importlib.import_module(module_name)
    assert module.__file__ is not None
    return Path(module.__file__).resolve().parent


def assemble_layer(
    board: Board,
    release: FamilyRelease,
    dest: Path,
) -> Path:
    """Assemble meta-rugix-bsp in *dest* from components and generated files.

    Returns the path to the assembled layer directory.
    """
    layer_dir = dest / "meta-rugix-bsp"
    if layer_dir.exists():
        shutil.rmtree(layer_dir)

    # 1. Copy common layer components.
    shutil.copytree(LAYERS_COMMON, layer_dir)

    # 2. Copy family-specific boot.cmd into the boot-script recipe.
    fam_dir = family_dir(board)
    boot_cmd = fam_dir / "boot.cmd"
    if boot_cmd.exists():
        files_dir = layer_dir / "recipes-bsp" / "rugix-boot-script" / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(boot_cmd, files_dir / "boot.cmd")
    else:
        # Families without boot.cmd (e.g. Jetson UEFI) must not ship the
        # U-Boot script recipe — BitBake parses all layer .bb files and would
        # fail on the missing file://boot.cmd SRC_URI entry.
        boot_script_dir = layer_dir / "recipes-bsp" / "rugix-boot-script"
        if boot_script_dir.exists():
            shutil.rmtree(boot_script_dir)

    # 3. Generate kernel bbappend for the board's kernel recipe.
    kernel_dir = layer_dir / "recipes-kernel" / "linux"
    kernel_dir.mkdir(parents=True, exist_ok=True)
    kernel_recipe = board.family.kernel_recipe
    bbappend = kernel_dir / f"{kernel_recipe}_%.bbappend"
    fragments = ["rugix.cfg"]
    for fragment in board.kernel_fragments:
        src = fam_dir / "kernel" / fragment
        if not src.is_file():
            raise FileNotFoundError(f"kernel fragment {fragment!r} not found at {src}")
        shutil.copy2(src, kernel_dir / "files" / fragment)
        fragments.append(fragment)
    src_uri = " ".join(f"file://{name}" for name in fragments)
    bbappend.write_text(
        'FILESEXTRAPATHS:prepend := "${THISDIR}/files:"\n'
        f'SRC_URI:append = " {src_uri}"\n'
    )

    # 4. Board-selected overlay (extra bbappends/recipes from the family).
    if board.layer_overlay is not None:
        overlay = fam_dir / board.layer_overlay
        if not overlay.is_dir():
            raise FileNotFoundError(f"layer overlay {overlay} not found")
        shutil.copytree(overlay, layer_dir, dirs_exist_ok=True)

    return layer_dir

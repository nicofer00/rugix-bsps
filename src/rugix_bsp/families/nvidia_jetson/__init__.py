"""NVIDIA Jetson board family (OE4T meta-tegra)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from rugix_bsp.models import (
    BoardFamily,
    BundlePayload,
    DiskLayout,
    FamilyRelease,
    Partition,
    ResolvedConfig,
)

_TEGRA_LOCAL_CONF = """\
LICENSE_FLAGS_ACCEPTED += "commercial"
"""

# Base repos for OE4T meta-tegra Yocto builds (scarthgap / L4T R36.5.x).
_TEGRA_REPOS_SCARTHGAP: dict[str, Any] = {
    "poky": {
        "url": "https://git.yoctoproject.org/poky",
        "branch": "scarthgap",
        "layers": {"meta": None, "meta-poky": None, "meta-yocto-bsp": None},
    },
    "meta-openembedded": {
        "url": "https://github.com/openembedded/meta-openembedded.git",
        "branch": "scarthgap",
        "layers": {
            "meta-oe": None,
            "meta-python": None,
            "meta-networking": None,
            "meta-filesystems": None,
        },
    },
    "meta-tegra": {
        "url": "https://github.com/OE4T/meta-tegra.git",
        "branch": "scarthgap",
    },
}


@dataclass
class NvidiaJetsonFamily(BoardFamily):
    """NVIDIA Jetson board family (kernel + dtbs + modules only).

    First iteration: meta-tegra `virtual/kernel` build, no raw bootloader
    blobs on user storage (Jetson uses on-module QSPI / UEFI). Flash and
    A/B integration are explicit follow-ups; see plan.
    """

    def resolve(self, metadata: dict[str, Any]) -> ResolvedConfig:
        return ResolvedConfig(
            disk_layout=DiskLayout(
                raw_blobs=[],
                partitions=[
                    Partition("config", "64M", filesystem="fat32", root="config"),
                    Partition("boot-a", "128M", filesystem="fat32", root="boot"),
                    Partition("boot-b", "128M", filesystem="fat32"),
                    Partition("system-a", root="system"),
                ],
            ),
            bundle_payloads=[
                BundlePayload(slot="boot", partition=2),
                BundlePayload(slot="system", partition=4),
            ],
        )


FAMILY = NvidiaJetsonFamily(
    name="nvidia-jetson",
    releases={
        "r36.5.2": FamilyRelease(
            name="r36.5.2",
            repos=_TEGRA_REPOS_SCARTHGAP,
            local_conf=_TEGRA_LOCAL_CONF,
        ),
    },
    architecture="arm64",
    # OE4T scarthgap / L4T R36.5.x provider (see tegra-common.inc).
    kernel_recipe="linux-jammy-nvidia-tegra",
    kas_targets=["virtual/kernel"],
)

---
name: Add NVIDIA Jetson AGX Orin BSP
overview: Introduce a new `nvidia-jetson` board family driven by the OE4T meta-tegra scarthgap layer, with `jetson-agx-orin-devkit` as the first board on L4T R36.4.x / JetPack 6, scoped to a kernel + dtbs + modules BSP archive — explicitly deferring Jetson-specific boot/flash/A/B integration to documented follow-ups.
todos:
  - id: family-package
    content: "Create src/rugix_bsp/families/nvidia_jetson/__init__.py: NvidiaJetsonFamily with poky+meta-openembedded+meta-tegra repos pinned to scarthgap, linux-tegra kernel, kas_targets=['virtual/kernel'], release r36.4.3, ResolvedConfig with empty raw_blobs"
    status: pending
  - id: board-toml
    content: Create src/rugix_bsp/families/nvidia_jetson/boards/jetson-agx-orin-devkit.toml (machine=jetson-agx-orin-devkit, releases=['r36.4.3'])
    status: pending
  - id: verify-list
    content: Run `uv run python -m rugix_bsp.cli list` to confirm the board is discovered
    status: pending
  - id: verify-kas-config
    content: Run `just kas-config jetson-agx-orin-devkit --release r36.4.3` to confirm KAS YAML is well-formed
    status: pending
isProject: false
---

# Add NVIDIA Jetson AGX Orin (JetPack 6) BSP

## Decisions locked in

- **Build path**: OE4T [`meta-tegra`](https://github.com/OE4T/meta-tegra) (Yocto) on the `scarthgap` branch, plugging straight into the existing `KasRunner` / `kas-container` pipeline.
- **First release**: L4T **R36.4.x / JetPack 6** (release name `r36.4.3`), tracked via the `scarthgap` branch of meta-tegra + openembedded-core + meta-openembedded.
- **Machine**: `jetson-agx-orin-devkit` (P3701-0000 module in P3737-0000 carrier).
- **Scope**: minimum-viable BSP — kernel `Image`, dtbs, and kernel modules only. No raw firmware blobs, no `boot.scr`, no flash.sh integration, no UEFI A/B logic. This passes through [`extract_bsp`](src/rugix_bsp/extract.py) cleanly because raw-blob extraction is keyed off `disk_layout.raw_blobs` (empty list = no work).

## How this fits the existing architecture

```mermaid
flowchart LR
  subgraph repo [src/rugix_bsp/families/]
    NewPkg["nvidia_jetson/__init__.py (new)"]
    NewBoard["nvidia_jetson/boards/jetson-agx-orin-devkit.toml (new)"]
  end
  Registry["registry.discover_families() (auto-picks up new package)"]
  Project["kas/project.generate_kas_config()"]
  Runner["kas/runner.KasRunner"]
  Extract["extract.extract_bsp() (unchanged)"]

  NewPkg --> Registry
  NewBoard --> Registry
  Registry --> Project --> Runner --> Extract
```

No changes are required in [`registry.py`](src/rugix_bsp/registry.py), [`kas/project.py`](src/rugix_bsp/kas/project.py), [`kas/runner.py`](src/rugix_bsp/kas/runner.py), or [`extract.py`](src/rugix_bsp/extract.py) for the first iteration — the new family slots into the existing data model.

## Implementation steps

### 1. New family package `src/rugix_bsp/families/nvidia_jetson/`

Mirror the structure of [`families/rockchip/__init__.py`](src/rugix_bsp/families/rockchip/__init__.py) and [`families/nxp_imx/__init__.py`](src/rugix_bsp/families/nxp_imx/__init__.py).

**`__init__.py`** defines `FAMILY: NvidiaJetsonFamily`:

- `name = "nvidia-jetson"`, `architecture = "arm64"`, `kernel_recipe = "linux-tegra"`.
- `kas_targets = ["virtual/kernel"]` — Jetson uses UEFI/extlinux, so we drop the `rugix-boot-script` target that nxp_imx and rockchip use.
- `releases = { "r36.4.3": FamilyRelease(name="r36.4.3", repos=_TEGRA_REPOS_SCARTHGAP, local_conf=_TEGRA_LOCAL_CONF) }` — pinned by branch initially (commits get locked by `kas-container lock` in CI, same as the other families).
- `_TEGRA_REPOS_SCARTHGAP` includes:
  - `poky` (branch `scarthgap`, layers `meta`, `meta-poky`, `meta-yocto-bsp`)
  - `meta-openembedded` (branch `scarthgap`, layers `meta-oe`, `meta-python`, `meta-networking`, `meta-filesystems`)
  - `meta-tegra` from `https://github.com/OE4T/meta-tegra.git` branch `scarthgap`
- `_TEGRA_LOCAL_CONF`: at minimum `LICENSE_FLAGS_ACCEPTED += "commercial"` (NVIDIA EULA-flagged packages). No DISTRO_FEATURES tweaks for a `virtual/kernel`-only build.
- `NvidiaJetsonFamily.resolve()` returns a `ResolvedConfig` with:
  - `disk_layout.raw_blobs = []` (no raw-offset bootloader on Jetson user storage)
  - Partition layout reusing the established `config / boot-a / boot-b / system-a` shape so the BSP archive remains structurally consistent with the other families (consumers / downstream rugix-bakery flow don't break). This is structurally valid but not Jetson-flash-correct — explicitly a follow-up.
  - `bundle_payloads = [BundlePayload(slot="boot", partition=2), BundlePayload(slot="system", partition=4)]`.

### 2. Board TOML `src/rugix_bsp/families/nvidia_jetson/boards/jetson-agx-orin-devkit.toml`

Modeled on [`boards/nxp-imx91-frdm.toml`](src/rugix_bsp/families/nxp_imx/boards/nxp-imx91-frdm.toml):

```toml
[board]
machine = "jetson-agx-orin-devkit"
description = "NVIDIA Jetson AGX Orin Developer Kit (P3701-0000 module in P3737 carrier)"
vendor = "NVIDIA"
support = "community"
releases = ["r36.4.3"]
```

No `repo-groups` / `repos` / `release-repos` needed for the first board.

### 3. Verification (after plan approval)

- `uv run python -m rugix_bsp.cli list` shows `jetson-agx-orin-devkit` with release `r36.4.3`.
- `just kas-config jetson-agx-orin-devkit --release r36.4.3` emits a valid kas YAML with `machine: jetson-agx-orin-devkit`, `distro: poky`, and the three Tegra-related repos.
- Smoke build (long-running, network/disk heavy — NVIDIA tarballs download during do_compile):
  `just build jetson-agx-orin-devkit --release r36.4.3`
  Expect: `roots/system/usr/lib/modules/<kver>-tegra/`, `roots/boot/Image`, `roots/boot/dtbs/tegra234-p3737-0000+p3701-0000-nv.dtb`, empty `artifacts/firmware/`.

## Explicit follow-ups (NOT in this plan)

Documenting these inline so they don't get lost:

- **UEFI / extlinux boot flow**: [`extract.py`](src/rugix_bsp/extract.py) currently writes a u-boot-shaped `config_root` (`boot.scr` + `fw_env.config`). Neither applies to Jetson. Needs a new model concept (e.g. `BootFlow` per family) and a divergent `extract_bsp` path.
- **First-flash story**: AGX Orin first-flash requires NVIDIA's `Linux_for_Tegra/flash.sh` (or `tools/kernel_flash/l4t_initrd_flash.sh` for NVMe). Either stage `tegraflash` artifacts into `artifacts/` (meta-tegra builds them when `IMAGE_FSTYPES += "tegraflash"` is set) or document an out-of-band flashing step. Out of scope this round.
- **A/B updates**: Jetson UEFI has its own BootChain A/B (`nvbootctrl`) — Rugix's `system.toml` / `bundle_payloads` model needs adaptation to interoperate, otherwise updates won't take effect.
- **Additional Jetson modules**: Once AGX Orin is shaken out, adding `jetson-orin-nano-devkit`, `jetson-orin-nano-devkit-nvme`, `p3509-a02-p3767-0000` (Orin NX 16GB in Xavier NX carrier), etc. is a board-TOML-per-machine addition under the same family.
- **README / `examples/`**: [`README.md`](README.md) supported-boards table and any example project for Jetson are intentionally deferred — Jetson isn't usefully consumable end-to-end until the flash/A/B follow-ups land.
- **Commit-pin meta-tegra**: First iteration uses branch pins; the lockfile generated by `kas-container lock` (saved into `bsp/kas-project/kas.lock.yaml`) gives per-build reproducibility. Long-term we may want to pin specific commits in `_TEGRA_REPOS_SCARTHGAP` to align with a named L4T point release.

## Files touched

- New: `src/rugix_bsp/families/nvidia_jetson/__init__.py`
- New: `src/rugix_bsp/families/nvidia_jetson/boards/jetson-agx-orin-devkit.toml`

That's it for the plan's primary scope.

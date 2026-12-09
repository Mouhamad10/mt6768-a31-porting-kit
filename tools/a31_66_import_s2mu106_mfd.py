#!/usr/bin/env python3
"""Stage the pinned 6.6 S2MU106 MFD core into a writable module tree.

This deliberately imports only the common MFD/IRQ layer. Charger, fuel gauge,
MUIC and USB-PD are separate ports and remain disabled by this operation.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path


DONOR_ROOT = Path("kernel/kernel_device_modules-6.6")
FILES = (
    "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/Kconfig",
    "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/Makefile",
    "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/s2mu106_core.c",
    "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/s2mu106_irq.c",
    "include/linux/ssdev_in_mtk/mfd/samsung/s2mu106.h",
)
PARENT_KCONFIG = "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/Kconfig"
PARENT_MAKEFILE = "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/Makefile"


def plan(donor: Path, target: Path) -> list[tuple[Path, Path]]:
    source_root = donor / DONOR_ROOT
    missing = [str(source_root / relative) for relative in FILES if not (source_root / relative).is_file()]
    if missing:
        raise ValueError("missing pinned donor files: " + ", ".join(missing))
    return [(source_root / relative, target / relative) for relative in FILES]


def apply(entries: list[tuple[Path, Path]], target: Path) -> None:
    collisions = [str(destination) for _, destination in entries if destination.exists()]
    kconfig = target / PARENT_KCONFIG
    makefile = target / PARENT_MAKEFILE
    if collisions:
        raise ValueError("refusing to replace existing target files: " + ", ".join(collisions))
    if kconfig.exists() or makefile.exists():
        raise ValueError("refusing to replace existing S2MU106 parent integration files")
    for source, destination in entries:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    kconfig.parent.mkdir(parents=True, exist_ok=True)
    kconfig.write_text('source "$(KCONFIG_EXT_PREFIX)drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/Kconfig"\n', encoding="utf-8")
    makefile.write_text("obj-$(CONFIG_MFD_S2MU106) += s2mu106/\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--donor", required=True, type=Path)
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    entries = plan(args.donor, args.target)
    for source, destination in entries:
        print(f"{source} -> {destination}")
    if args.apply:
        apply(entries, args.target)
        print("S2MU106 MFD core staged; enable CONFIG_MFD_S2MU106 only after Kconfig parent registration review.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

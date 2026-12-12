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
ROOT_KCONFIG = "drivers/misc/mediatek/Kconfig"
ROOT_MAKEFILE = "drivers/misc/mediatek/Makefile"
KCONFIG_ANCHOR = 'source "$(KCONFIG_EXT_PREFIX)drivers/misc/mediatek/pmic_tia/Kconfig"\n'
MAKEFILE_ANCHOR = "obj-$(CONFIG_MTK_PMIC_TIA) += pmic_tia/\n"
KCONFIG_ENTRY = 'source "$(KCONFIG_EXT_PREFIX)drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/Kconfig"\n'
MAKEFILE_ENTRY = "obj-$(CONFIG_MFD_S2MU106) += ssdev_in_mtk/mfd/slsi/\n"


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
    root_kconfig = target / ROOT_KCONFIG
    root_makefile = target / ROOT_MAKEFILE
    if collisions:
        raise ValueError("refusing to replace existing target files: " + ", ".join(collisions))
    if kconfig.exists() or makefile.exists():
        raise ValueError("refusing to replace existing S2MU106 parent integration files")
    if not root_kconfig.is_file() or not root_makefile.is_file():
        raise ValueError("target MediaTek Kconfig and Makefile are required")
    root_kconfig_text = root_kconfig.read_text(encoding="utf-8")
    root_makefile_text = root_makefile.read_text(encoding="utf-8")
    if KCONFIG_ENTRY in root_kconfig_text or MAKEFILE_ENTRY in root_makefile_text:
        raise ValueError("S2MU106 MFD root integration is already present")
    if KCONFIG_ANCHOR not in root_kconfig_text or MAKEFILE_ANCHOR not in root_makefile_text:
        raise ValueError("target MediaTek integration anchors do not match the pinned 6.6 tree")
    for source, destination in entries:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        if destination.name == "s2mu106_irq.c":
            # No child IRQ groups are enabled during core-only bring-up.
            # Keep storage nonempty; group iteration still uses GROUP_NR.
            text = destination.read_text(encoding="utf-8")
            text = text.replace(
                "u8 irq_reg[S2MU106_IRQ_GROUP_NR] = {0, };",
                "u8 irq_reg[S2MU106_IRQ_GROUP_NR ? S2MU106_IRQ_GROUP_NR : 1] = {0, };",
            )
            destination.write_text(text, encoding="utf-8")
    kconfig.parent.mkdir(parents=True, exist_ok=True)
    kconfig.write_text('source "$(KCONFIG_EXT_PREFIX)drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/Kconfig"\n', encoding="utf-8")
    makefile.write_text("obj-$(CONFIG_MFD_S2MU106) += s2mu106/\n", encoding="utf-8")
    root_kconfig.write_text(root_kconfig_text.replace(KCONFIG_ANCHOR, KCONFIG_ANCHOR + KCONFIG_ENTRY), encoding="utf-8")
    root_makefile.write_text(root_makefile_text.replace(MAKEFILE_ANCHOR, MAKEFILE_ANCHOR + MAKEFILE_ENTRY), encoding="utf-8")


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
        print("S2MU106 MFD core staged and registered; charger, fuel gauge, MUIC and PD remain disabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

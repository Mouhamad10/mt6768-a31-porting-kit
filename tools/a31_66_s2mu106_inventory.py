#!/usr/bin/env python3
"""Inventory the pinned S2MU106 6.6 donor against the MT6768 module tree."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

SUBTREE = Path("kernel/kernel_device_modules-6.6")
REQUIRED = (
    "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/s2mu106_core.c",
    "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/s2mu106_irq.c",
    "drivers/misc/mediatek/ssdev_in_mtk/muic/s2mu106-muic.c",
    "drivers/misc/mediatek/ssdev_in_mtk/muic/s2mu106-muic-afc.c",
    "drivers/misc/mediatek/ssdev_in_mtk/typec/slsi/s2mu106/s2mu106-usbpd.c",
    "include/linux/ssdev_in_mtk/mfd/samsung/s2mu106.h",
)
FUEL_GAUGE_MARKER = "drivers/misc/mediatek/ssdev_in_mtk/battery/fuelgauge/s2mu106"
INCLUDE = re.compile(r'^\s*#include <(linux/ssdev_in_mtk/[^>]+)>', re.MULTILINE)


def inventory(donor: Path, target: Path) -> dict:
    root = donor / SUBTREE
    if not root.is_dir() or not target.is_dir():
        raise ValueError("donor and target must be source directories")
    donor_paths = [path for path in REQUIRED if (root / path).is_file()]
    target_paths = [path for path in REQUIRED if (target / path).is_file()]
    headers = set()
    for path in donor_paths:
        if path.endswith(".c"):
            headers.update(INCLUDE.findall((root / path).read_text(encoding="utf-8")))
    missing_headers = sorted(header for header in headers if not (target / "include" / header).is_file())
    fuel_gauge_available = (root / FUEL_GAUGE_MARKER).is_dir()
    return {
        "schema": 1,
        "mode": "read-only-s2mu106-donor-inventory",
        "donor": str(root.resolve()),
        "target": str(target.resolve()),
        "required_paths": list(REQUIRED),
        "donor_paths_present": donor_paths,
        "target_paths_present": target_paths,
        "target_missing_donor_headers": missing_headers,
        "fuel_gauge_donor_present": fuel_gauge_available,
        "summary": {
            "mfd_muic_usbpd_donor_complete": len(donor_paths) == len(REQUIRED),
            "target_has_no_s2mu106_stack": not target_paths,
            "target_missing_donor_headers_count": len(missing_headers),
            "fuel_gauge_port_blocked": not fuel_gauge_available,
            "flashable": False,
            "reason": "Inventory only. No donor source is copied or enabled.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--donor", required=True, type=Path)
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = inventory(args.donor, args.target)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


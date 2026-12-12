#!/usr/bin/env python3
'''Report whether the pinned trees contain the A31 base-DTB and DTBO targets.'''

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

DTB_TARGET = re.compile(r"^dtb-.*\+=\s+([^\s]+)", re.MULTILINE)
DTBO_TARGET = re.compile(r"^dtbo-.*\+=\s+([^\s]+)", re.MULTILINE)
STOCK_DTBO = "arch/arm64/boot/dts/mediatek/a31/a31_cis_ser_w00_r00.dts"
STOCK_DTBO_R03 = "arch/arm64/boot/dts/mediatek/a31/a31_cis_ser_w00_r03.dts"


def gate(kernel_modules: Path, a31_stock: Path | None = None) -> dict:
    makefile = kernel_modules / "arch/arm64/boot/dts/mediatek/Makefile"
    a31_dts = kernel_modules / "arch/arm64/boot/dts/mediatek/a31"
    if not makefile.is_file():
        raise ValueError("missing MediaTek DTS Makefile")
    targets = sorted(DTB_TARGET.findall(makefile.read_text(encoding="utf-8")))
    dtbo_targets = sorted(DTBO_TARGET.findall(makefile.read_text(encoding="utf-8")))
    a31_targets = [target for target in targets if "a31" in target.lower()]
    a31_dtbo_targets = [target for target in dtbo_targets if "a31" in target.lower()]
    mt6768_targets = [target for target in targets if "mt6768" in target.lower()]
    base_dtb_target_ready = "mt6768.dtb" in targets
    stock_dtbo_sources = []
    if a31_stock is not None:
        stock_dtbo_sources = [
            path for path in (STOCK_DTBO, STOCK_DTBO_R03)
            if (a31_stock / path).is_file()
        ]
    a31_dtbo_source_present = any((a31_dts / name).is_file() for name in (
        "a31_cis_ser_w00_r00.dts", "a31_cis_ser_w00_r03.dts"
    ))
    a31_dtbo_target_ready = bool(a31_dtbo_targets) and a31_dtbo_source_present
    return {
        "schema": 1,
        "mode": "read-only-dtb-build-gate",
        "kernel_modules": str(kernel_modules.resolve()),
        "mediatek_makefile": str(makefile.resolve()),
        "a31_dts_directory_present": a31_dts.is_dir(),
        "a31_dtb_targets": a31_targets,
        "a31_dtbo_targets": a31_dtbo_targets,
        "a31_dtbo_source_present": a31_dtbo_source_present,
        "stock_a31_dtbo_sources": stock_dtbo_sources,
        "base_dtb_target_ready": base_dtb_target_ready,
        "mt6768_dtb_targets": mt6768_targets,
        "summary": {
            "a31_dtb_target_ready": base_dtb_target_ready and a31_dtbo_target_ready,
            "flashable": False,
            "reason": (
                "Explicit MT6768 base DTB and A31 DTBO targets are present; hardware and boot validation still required."
                if base_dtb_target_ready and a31_dtbo_target_ready else
                "A31 requires both mt6768.dtb and an A31 DTBO target. Do not build or package an A31 boot image."
            ),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel-modules", required=True, type=Path)
    parser.add_argument("--a31-stock", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = gate(args.kernel_modules, args.a31_stock)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


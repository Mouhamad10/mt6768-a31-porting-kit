#!/usr/bin/env python3
'''Report whether the pinned trees contain an explicit A31 DTB build target.'''

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

DTB_TARGET = re.compile(r"^dtb-.*\+=\s+([^\s]+)", re.MULTILINE)


def gate(kernel_modules: Path) -> dict:
    makefile = kernel_modules / "arch/arm64/boot/dts/mediatek/Makefile"
    a31_dts = kernel_modules / "arch/arm64/boot/dts/mediatek/a31"
    if not makefile.is_file():
        raise ValueError("missing MediaTek DTS Makefile")
    targets = sorted(DTB_TARGET.findall(makefile.read_text(encoding="utf-8")))
    a31_targets = [target for target in targets if "a31" in target.lower()]
    mt6768_targets = [target for target in targets if "mt6768" in target.lower()]
    return {
        "schema": 1,
        "mode": "read-only-dtb-build-gate",
        "kernel_modules": str(kernel_modules.resolve()),
        "mediatek_makefile": str(makefile.resolve()),
        "a31_dts_directory_present": a31_dts.is_dir(),
        "a31_dtb_targets": a31_targets,
        "mt6768_dtb_targets": mt6768_targets,
        "summary": {
            "a31_dtb_target_ready": bool(a31_targets),
            "flashable": False,
            "reason": (
                "Explicit A31 DTB target present; hardware and boot validation still required."
                if a31_targets else
                "No explicit A31 DTB target exists. Do not build or package an A31 boot image."
            ),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel-modules", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = gate(args.kernel_modules)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


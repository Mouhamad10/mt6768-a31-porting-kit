#!/usr/bin/env python3
'''Audit A31 board-DTS label references against an MT6768 SoC DTS.

The tool is intentionally read-only: resolving a label only says that a
candidate SoC node exists.  It does not prove compatible properties, drivers,
or a bootable A31 device tree.
'''

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


REFERENCE = re.compile(r"&([A-Za-z_][A-Za-z0-9_]*)")
LABEL = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", re.MULTILINE)


def labels(path: Path) -> set[str]:
    return set(LABEL.findall(path.read_text(encoding="utf-8")))


def audit(board_dts: Path, soc_dts: Path) -> dict:
    if not board_dts.is_file() or not soc_dts.is_file():
        raise ValueError("--board-dts and --soc-dts must be readable DTS files")
    board_text = board_dts.read_text(encoding="utf-8")
    references = set(REFERENCE.findall(board_text))
    board_labels = set(LABEL.findall(board_text))
    soc_labels = labels(soc_dts)
    resolved_by_board = sorted(references & board_labels)
    resolved_by_soc = sorted((references - board_labels) & soc_labels)
    unresolved = sorted(references - board_labels - soc_labels)
    return {
        "schema": 1,
        "mode": "read-only-dts-label-audit",
        "board_dts": str(board_dts.resolve()),
        "soc_dts": str(soc_dts.resolve()),
        "references": sorted(references),
        "resolved_by_board": resolved_by_board,
        "resolved_by_soc": resolved_by_soc,
        "unresolved_by_soc": unresolved,
        "summary": {
            "reference_count": len(references),
            "resolved_count": len(resolved_by_board) + len(resolved_by_soc),
            "unresolved_count": len(unresolved),
            "flashable": False,
            "reason": "Label matching only. Board DTS properties and drivers still require a reviewed port.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board-dts", required=True, type=Path)
    parser.add_argument("--soc-dts", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = audit(args.board_dts, args.soc_dts)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

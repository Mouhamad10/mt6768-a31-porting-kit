#!/usr/bin/env python3
"""Validate pinned A31 boot packaging facts without creating a boot image."""

import argparse
import json
import re
from pathlib import Path


def assignments(text):
    found = {}
    for line in text.splitlines():
        match = re.match(r"^([A-Z0-9_]+)\s*:?=\s*(.*?)\s*$", line)
        if match:
            found[match.group(1)] = match.group(2)
    return found


def normalized(value):
    try:
        return int(str(value), 0)
    except (TypeError, ValueError):
        return str(value)


def audit(contract, board_text, bootimg_text):
    values = assignments(board_text)
    errors = []
    observed = {}
    for key, expected in contract["expected"].items():
        if key in {"board_id", "samsung_trailer"}:
            continue
        actual = values.get(key)
        observed[key] = actual
        if actual is None or normalized(actual) != normalized(expected):
            errors.append(f"{key}: expected {expected!r}, got {actual!r}")

    board_id = contract["expected"]["board_id"]
    if not re.search(r'--board\s+"' + re.escape(board_id) + r'"', board_text):
        errors.append(f"missing mkbootimg board id {board_id}")

    trailer = contract["expected"]["samsung_trailer"]
    if not re.search(r'echo\s+-n\s+"' + re.escape(trailer) + r'"', bootimg_text):
        errors.append(f"missing Samsung trailer {trailer}")

    boundaries = contract["boundaries"]
    safety = {
        "permissive_cmdline_present": "androidboot.selinux=permissive" in board_text,
        "test_avb_key_present": "external/avb/test/data/testkey" in board_text,
        "stock_boot_binary_present": False,
        "stock_dtb_table_present": False,
    }
    if not boundaries.get("stock_boot_binary_required_before_packaging"):
        errors.append("contract must require a stock boot binary")
    if not boundaries.get("stock_dtb_table_required_before_packaging"):
        errors.append("contract must require a stock DT table")

    return {
        "schema": 1,
        "status": "pass" if not errors else "fail",
        "device": contract["device"],
        "stock_firmware": contract["stock_firmware"],
        "packaging_reference": contract["packaging_reference"],
        "observed": observed,
        "safety": safety,
        "errors": errors,
        "claim": "packaging metadata validated; no boot image created",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--board-config", required=True, type=Path)
    parser.add_argument("--bootimg-mk", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    result = audit(
        json.loads(args.contract.read_text()),
        args.board_config.read_text(),
        args.bootimg_mk.read_text(),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    if result["errors"]:
        raise SystemExit("\n".join(result["errors"]))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Validate the Android 6.6 eBPF configuration contract for the A31 port."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


REQUIRED_OPTIONS = (
    "CONFIG_BPF_SYSCALL",
    "CONFIG_BPF_JIT",
    "CONFIG_BPF_JIT_ALWAYS_ON",
    "CONFIG_BPF_LSM",
    "CONFIG_CGROUP_BPF",
    "CONFIG_DEBUG_INFO_BTF",
)


def parse_config(config: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in config.read_text().splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            name, value = line.split("=", 1)
            values[name] = value
    return values


def validate(config: Path) -> dict:
    values = parse_config(config)
    missing = [name for name in REQUIRED_OPTIONS if values.get(name) != "y"]
    return {
        "schema": 1,
        "mode": "config-preflight",
        "config": str(config.resolve()),
        "required": list(REQUIRED_OPTIONS),
        "missing": missing,
        "ready": not missing,
        "reason": "Configuration validation only. It does not provide MT6768 or A31 hardware support.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = validate(args.config)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

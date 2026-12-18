#!/usr/bin/env python3
"""Validate the built kernel config against reviewed A31 early-boot requirements."""

import argparse
import json
import re
from pathlib import Path


def parse_config(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("CONFIG_") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
        elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
            values[line[2:-11]] = "n"
    return values


def parse_requirements(text):
    required = {}
    for lineno, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"(CONFIG_[A-Za-z0-9_]+)=(.+)", line)
        if not match or "\\n" in line or "\\r" in line:
            raise ValueError(f"Malformed config requirement on line {lineno}")
        key, value = match.groups()
        if key in required:
            raise ValueError(f"Duplicate config requirement: {key}")
        required[key] = value
    return required


def audit(config_text, requirement_text):
    config = parse_config(config_text)
    required = parse_requirements(requirement_text)
    if not required:
        raise ValueError("No CONFIG requirements found")
    mismatches = {
        key: {"expected": expected, "actual": config.get(key, "absent")}
        for key, expected in sorted(required.items())
        if config.get(key) != expected
    }
    groups = {
        "filesystems": ["CONFIG_EXT4_FS", "CONFIG_F2FS_FS", "CONFIG_EROFS_FS"],
        "encryption": [
            "CONFIG_DM_CRYPT", "CONFIG_DM_VERITY", "CONFIG_FS_ENCRYPTION",
            "CONFIG_FS_ENCRYPTION_INLINE_CRYPT", "CONFIG_BLK_INLINE_ENCRYPTION",
        ],
        "storage": ["CONFIG_MMC", "CONFIG_MMC_BLOCK", "CONFIG_MMC_MTK"],
        "platform": ["CONFIG_ARCH_MEDIATEK", "CONFIG_COMMON_CLK_MEDIATEK", "CONFIG_MTK_PMIC_WRAP", "CONFIG_MFD_MT6397", "CONFIG_PINCTRL_MTK"],
        "diagnostics": [
            "CONFIG_PSTORE", "CONFIG_PSTORE_RAM",
            "CONFIG_PSTORE_CONSOLE", "CONFIG_PSTORE_PMSG",
        ],
        "android": [
            "CONFIG_ANDROID_BINDER_IPC", "CONFIG_ANDROID_BINDERFS",
            "CONFIG_CGROUPS", "CONFIG_SECCOMP", "CONFIG_SECURITY_SELINUX",
        ],
    }
    return {
        "schema": 1,
        "status": "pass" if not mismatches else "fail",
        "required_count": len(required),
        "requirements": {key: {"expected": value, "actual": config.get(key, "absent")} for key, value in sorted(required.items())},
        "mismatches": mismatches,
        "groups": {
            name: {key: config.get(key, "absent") for key in keys}
            for name, keys in groups.items()
        },
        "boundaries": {
            "generic_early_boot_only": True,
            "mt6768_controller_integration_verified": False,
            "samsung_sdp_verified": False,
            "physical_boot_verified": False,
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--requirements", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.config.read_text(), args.requirements.read_text())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    if result["mismatches"]:
        for key, mismatch in result["mismatches"].items():
            print(f"{key}: expected {mismatch['expected']}, got {mismatch['actual']}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()

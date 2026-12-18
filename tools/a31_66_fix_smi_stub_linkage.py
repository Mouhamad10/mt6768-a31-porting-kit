#!/usr/bin/env python3
"""Make the two pinned disabled-SMI fallback definitions TU-local."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


PINNED_SHA256 = "7152071c0c213a51a9c4a3dbdb67c943420b916ee08660e81b2899ccb54a5d72"
REPLACEMENTS = {
    "s32 mtk_smi_golden_set(bool enable, bool is_larb, u32 id, u32 port)\n{":
        "static inline s32\nmtk_smi_golden_set(bool enable, bool is_larb, u32 id, u32 port)\n{",
    "int smi_ut_dump_get(const char *val, const struct kernel_param *kp)\n{":
        "static inline int\nsmi_ut_dump_get(const char *val, const struct kernel_param *kp)\n{",
}


def transform(source: str) -> str:
    result = source
    for old, new in REPLACEMENTS.items():
        if result.count(old) != 1:
            raise ValueError(f"unexpected SMI fallback count for {old.split('(')[0].strip()}")
        if new in result:
            raise ValueError("SMI fallback linkage fix already present")
        result = result.replace(old, new, 1)
    for old in REPLACEMENTS:
        if old in result:
            raise ValueError("strong disabled-SMI fallback remains")
    if result.count("s32 mtk_smi_golden_set(bool enable, bool is_larb, u32 id, u32 port);") != 1:
        raise ValueError("enabled-SMI golden-set declaration drift")
    if result.count("int smi_ut_dump_get(const char *val, const struct kernel_param *kp);") != 1:
        raise ValueError("enabled-SMI dump declaration drift")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("header", type=Path)
    parser.add_argument("--allow-fixture", action="store_true")
    args = parser.parse_args()
    original = args.header.read_text()
    digest = hashlib.sha256(original.encode()).hexdigest()
    if not args.allow_fixture and digest != PINNED_SHA256:
        raise ValueError(f"pinned native SMI header drift: {digest}")
    args.header.write_text(transform(original))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

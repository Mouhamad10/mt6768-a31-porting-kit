#!/usr/bin/env python3
"""Validate the conservative A31 DTS-foundation source-selection record."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


ALLOWED = {
    "candidate-requires-api-review",
    "candidate-requires-board-review",
    "blocked-no-mt6768-label",
    "blocked-no-6.6-label",
    "blocked-label-and-binding-review",
}


def validate(manifest: Path, modules: Path) -> dict:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or data.get("flashable") is not False:
        raise ValueError("manifest must be schema 1 and explicitly non-flashable")
    labels = data.get("labels")
    if not isinstance(labels, dict) or not labels:
        raise ValueError("manifest must contain label records")
    records = []
    for label, entry in sorted(labels.items()):
        state = entry.get("state")
        if state not in ALLOWED:
            raise ValueError(f"{label}: unsupported state")
        candidate = entry.get("candidate")
        if candidate and not (modules / candidate).is_file():
            raise ValueError(f"{label}: candidate is absent from pinned module source")
        records.append({"label": label, "state": state, "candidate": candidate})
    return {
        "schema": 1,
        "mode": "read-only-dts-foundation-preflight",
        "manifest": str(manifest.resolve()),
        "kernel_modules": str(modules.resolve()),
        "records": records,
        "summary": {
            "candidate_count": sum(item["candidate"] is not None for item in records),
            "blocked_count": sum(item["state"].startswith("blocked-") for item in records),
            "flashable": False,
            "reason": "Candidate presence only; no DTS include, node, driver or DTB is created.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--kernel-modules", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = validate(args.manifest, args.kernel_modules)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

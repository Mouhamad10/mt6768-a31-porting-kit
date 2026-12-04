#!/usr/bin/env python3
"""Verify a rebuilt system image against an explicitly verified target LP size.

This tool never infers partition capacity from the image being checked. It only
uses the target profile's independently sourced system_partition_limit_bytes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def assess(image: Path, profile_data: dict[str, Any], model: str = "SM-A315F") -> dict[str, Any]:
    profiles = profile_data.get("profiles", {})
    profile = profiles.get(model, {}) if isinstance(profiles, dict) else {}
    image_size = image.stat().st_size
    limit = profile.get("system_partition_limit_bytes")
    verified = profile.get("capacity_verified") is True and positive_int(limit)

    if not verified:
        status = "CAPACITY_UNVERIFIED"
        fits = None
        oversize = None
        headroom = None
    else:
        fits = image_size <= limit
        oversize = max(0, image_size - limit)
        headroom = max(0, limit - image_size)
        status = "PASS_FIT" if fits else "BLOCKED_OVERSIZE"

    group_max = profile.get("system_partition_group_maximum_size_bytes")
    group_allocated = profile.get("super_group_allocated_partition_bytes")
    alignment = profile.get("super_partition_alignment_bytes")
    group_data_verified = (
        positive_int(group_max) and positive_int(group_allocated)
        and positive_int(alignment) and profile.get("system_partition_group") is not None
    )
    resize_target = None
    resize_growth = None
    group_headroom = None
    resize_fits_group = None
    remaining_group_headroom = None
    if group_data_verified and verified:
        resize_target = ((image_size + alignment - 1) // alignment) * alignment
        resize_growth = max(0, resize_target - limit)
        group_headroom = max(0, group_max - group_allocated)
        resize_fits_group = resize_growth <= group_headroom
        remaining_group_headroom = max(0, group_headroom - resize_growth)
        if fits:
            resize_status = "NOT_REQUIRED_IMAGE_FITS_CURRENT_PARTITION"
        elif resize_fits_group:
            resize_status = "STOCK_GROUP_HEADROOM_SUFFICIENT_LIVE_DEVICE_CONFIRMATION_REQUIRED"
        else:
            resize_status = "INSUFFICIENT_STOCK_GROUP_HEADROOM"
    else:
        resize_status = "NOT_VERIFIED_GROUP_METADATA_OR_PARTITION_CAPACITY"

    return {
        "schema": "a31-system-capacity-audit-v1",
        "status": status,
        "model": model,
        "image": str(image),
        "system_image_size_bytes": image_size,
        "system_image_sha256": sha256_file(image),
        "capacity_verified": verified,
        "system_partition_limit_bytes": limit if positive_int(limit) else None,
        "fits_current_system_partition": fits,
        "oversize_bytes": oversize,
        "headroom_bytes": headroom,
        "capacity_source": profile.get("capacity_source"),
        "firmware_build": profile.get("vendor_base"),
        "super_partition_size_bytes": profile.get("super_partition_size_bytes"),
        "super_allocated_partition_bytes": profile.get("super_allocated_partition_bytes"),
        "super_unallocated_bytes": profile.get("super_unallocated_bytes"),
        "system_partition_resize_status": profile.get("system_partition_resize_status", "not_verified"),
        "system_partition_group": profile.get("system_partition_group"),
        "system_partition_group_maximum_size_bytes": group_max if positive_int(group_max) else None,
        "super_group_allocated_partition_bytes": group_allocated if positive_int(group_allocated) else None,
        "system_partition_group_headroom_bytes": group_headroom,
        "system_partition_resize_alignment_bytes": alignment if positive_int(alignment) else None,
        "system_partition_resize_candidate_bytes": resize_target,
        "system_partition_resize_growth_bytes": resize_growth,
        "system_partition_resize_candidate_fits_stock_group": resize_fits_group,
        "system_partition_group_headroom_after_resize_bytes": remaining_group_headroom,
        "system_partition_resize_candidate_status": resize_status,
        "flash_ready": verified and fits is True,
        "limitations": [
            "A fit check against the current logical system partition does not prove bootability.",
            "Stock LP group headroom is only a resize candidate; live device LP metadata, active partition size, metadata slots and alignment must be checked before resizing.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--target-profile", type=Path, required=True)
    parser.add_argument("--model", default="SM-A315F")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.image.is_symlink() or args.target_profile.is_symlink():
        parser.error("image and target profile must not be symlinks")
    if not args.image.is_file():
        parser.error("system image must be a regular file")
    try:
        profile_data = json.loads(args.target_profile.read_text(encoding="utf-8"))
        if not isinstance(profile_data, dict):
            raise ValueError("target profile root must be an object")
        report = assess(args.image, profile_data, args.model)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Check a rebuilt System image against exact or explicitly supplied capacity evidence.

The image size is never used to infer partition capacity. The exact Samsung FUS
LP report remains the stock firmware reference. An explicit operator-supplied
logical System limit may override only the current partition-size comparison;
it does not establish live LP group geometry or flash readiness.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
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


def lp_metadata_values(lp_report: dict[str, Any]) -> dict[str, Any]:
    if lp_report.get("status") != "PASS":
        raise ValueError("LP metadata report status must be PASS")
    available = lp_report.get("available_partitions")
    if not isinstance(available, list):
        raise ValueError("LP metadata report has no available_partitions list")
    system = next((item for item in available if isinstance(item, dict) and item.get("name") == "system"), None)
    if not isinstance(system, dict) or not positive_int(system.get("size_bytes")):
        raise ValueError("LP metadata report has no valid system partition size")
    group_name = system.get("group_name")
    if not isinstance(group_name, str) or not group_name:
        raise ValueError("LP metadata System partition has no valid group name")
    capacity = lp_report.get("capacity_analysis")
    groups = capacity.get("groups") if isinstance(capacity, dict) else None
    if not isinstance(groups, list):
        raise ValueError("LP metadata report has no capacity_analysis.groups list")
    group = next((item for item in groups if isinstance(item, dict) and item.get("name") == group_name), None)
    if not isinstance(group, dict) or not positive_int(group.get("maximum_size_bytes")):
        raise ValueError("LP metadata report has no bounded maximum for the System partition group")
    allocated = group.get("allocated_partition_bytes")
    if not positive_int(allocated):
        raise ValueError("LP metadata report has no valid group allocation")
    computed_group_headroom = max(0, group["maximum_size_bytes"] - allocated)
    reported_group_headroom = group.get("remaining_within_group_bytes")
    if reported_group_headroom is not None and reported_group_headroom != computed_group_headroom:
        raise ValueError("LP metadata group headroom does not match maximum_size minus allocation")
    total_allocated = capacity.get("total_allocated_partition_bytes")
    if not positive_int(total_allocated):
        raise ValueError("LP metadata report has no total allocated partition size")
    group_allocated_sum = sum(
        item.get("allocated_partition_bytes", 0)
        for item in groups if isinstance(item, dict)
        and isinstance(item.get("allocated_partition_bytes", 0), int)
        and not isinstance(item.get("allocated_partition_bytes", 0), bool)
    )
    if group_allocated_sum != total_allocated:
        raise ValueError("LP metadata group allocations do not sum to total allocated partition bytes")
    backing = lp_report.get("backing_block_device")
    if not isinstance(backing, dict):
        raise ValueError("LP metadata report has no backing block device metadata")
    alignment = backing.get("alignment_bytes")
    try:
        alignment = int(alignment)
    except (TypeError, ValueError) as exc:
        raise ValueError("LP metadata report has no valid alignment") from exc
    if not positive_int(alignment):
        raise ValueError("LP metadata alignment must be positive")
    super_size = backing.get("size_bytes")
    if not positive_int(super_size):
        raise ValueError("LP metadata report has no valid super backing size")
    super_sha = (lp_report.get("input") or {}).get("sha256")
    if not isinstance(super_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", super_sha):
        raise ValueError("LP metadata report has no valid super image SHA-256")
    return {
        "verified": True,
        "system_partition_limit_bytes": system["size_bytes"],
        "system_partition_group": group_name,
        "system_partition_group_maximum_size_bytes": group["maximum_size_bytes"],
        "super_group_allocated_partition_bytes": allocated,
        "system_partition_group_headroom_bytes": max(0, group["maximum_size_bytes"] - allocated),
        "super_partition_alignment_bytes": alignment,
        "super_partition_size_bytes": super_size,
        "super_allocated_partition_bytes": total_allocated,
        "super_unallocated_bytes": capacity.get("unallocated_backing_bytes_upper_bound"),
        "lp_metadata_slot": lp_report.get("metadata_slot"),
        "lp_super_image_sha256": super_sha,
        "stock_lp_resize_permission_established": capacity.get("resize_permission_established") is True,
    }


def assess(
    image: Path,
    profile_data: dict[str, Any],
    model: str = "SM-A315F",
    lp_report: dict[str, Any] | None = None,
    system_partition_limit_bytes: int | None = None,
) -> dict[str, Any]:
    profiles = profile_data.get("profiles", {})
    profile = profiles.get(model, {}) if isinstance(profiles, dict) else {}
    image_size = image.stat().st_size
    lp_values = lp_metadata_values(lp_report) if lp_report is not None else {}
    operator_limit_supplied = system_partition_limit_bytes is not None
    if operator_limit_supplied and not positive_int(system_partition_limit_bytes):
        raise ValueError("operator-supplied System partition limit must be a positive integer")
    profile_limit = lp_values.get("system_partition_limit_bytes", profile.get("system_partition_limit_bytes"))
    limit = system_partition_limit_bytes if operator_limit_supplied else profile_limit
    verified = (
        positive_int(limit)
        if operator_limit_supplied
        else lp_values.get("verified") is True
        if lp_report is not None
        else profile.get("capacity_verified") is True and positive_int(limit)
    )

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

    group_max = lp_values.get("system_partition_group_maximum_size_bytes", profile.get("system_partition_group_maximum_size_bytes"))
    group_allocated = lp_values.get("super_group_allocated_partition_bytes", profile.get("super_group_allocated_partition_bytes"))
    alignment = lp_values.get("super_partition_alignment_bytes", profile.get("super_partition_alignment_bytes"))
    group_name = lp_values.get("system_partition_group", profile.get("system_partition_group"))
    group_data_verified = (
        not operator_limit_supplied
        and positive_int(group_max) and positive_int(group_allocated)
        and positive_int(alignment) and group_name is not None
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
    elif operator_limit_supplied:
        resize_status = "NOT_CALCULATED_OPERATOR_LIMIT_DOES_NOT_AUTHORIZE_RESIZE"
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
        "capacity_evidence_level": (
            "operator_supplied_not_independently_verified" if operator_limit_supplied
            else "exact_fus_lp_metadata" if lp_report is not None
            else "target_profile_reference"
        ),
        "capacity_verification_scope": (
            "Operator-supplied logical System partition size; no live lpdump/blockdev evidence is attached."
            if operator_limit_supplied else
            "Exact Samsung FUS firmware LP metadata reference; not a live-device measurement."
            if lp_report is not None else
            "Static target profile reference."
        ),
        "lp_reference_system_partition_limit_bytes": (
            lp_values.get("system_partition_limit_bytes") if lp_report is not None
            else profile.get("system_partition_limit_bytes")
        ),
        "system_partition_limit_bytes": limit if positive_int(limit) else None,
        "fits_current_system_partition": fits,
        "oversize_bytes": oversize,
        "headroom_bytes": headroom,
        "capacity_source": (
            "operator_supplied_system_partition_limit_bytes" if operator_limit_supplied
            else "Samsung FUS lpdump report" if lp_report is not None
            else profile.get("capacity_source")
        ),
        "firmware_build": profile.get("vendor_base"),
        "super_partition_size_bytes": lp_values.get("super_partition_size_bytes", profile.get("super_partition_size_bytes")),
        "super_allocated_partition_bytes": lp_values.get("super_allocated_partition_bytes", profile.get("super_allocated_partition_bytes")),
        "super_unallocated_bytes": lp_values.get("super_unallocated_bytes", profile.get("super_unallocated_bytes")),
        "lp_metadata_slot": lp_values.get("lp_metadata_slot"),
        "lp_super_image_sha256": lp_values.get("lp_super_image_sha256"),
        "stock_lp_resize_permission_established": lp_values.get("stock_lp_resize_permission_established", False),
        "system_partition_resize_status": profile.get("system_partition_resize_status", "not_verified"),
        "system_partition_group": group_name,
        "system_partition_group_maximum_size_bytes": group_max if positive_int(group_max) else None,
        "super_group_allocated_partition_bytes": group_allocated if positive_int(group_allocated) else None,
        "system_partition_group_headroom_bytes": group_headroom,
        "system_partition_resize_alignment_bytes": alignment if positive_int(alignment) else None,
        "system_partition_resize_candidate_bytes": resize_target,
        "system_partition_resize_growth_bytes": resize_growth,
        "system_partition_resize_candidate_fits_stock_group": resize_fits_group,
        "system_partition_group_headroom_after_resize_bytes": remaining_group_headroom,
        "system_partition_resize_candidate_status": resize_status,
        "capacity_gate_passed": verified and fits is True,
        "flash_ready": False,
        "flash_readiness_status": "NOT_ESTABLISHED_CAPACITY_AUDIT_ONLY",
        "limitations": [
            "This tool verifies capacity only; it never marks an image flash-ready or bootable.",
            "A fit check against the current logical system partition does not prove bootability.",
            "Stock LP group headroom is only a resize candidate; live device LP metadata, active partition size, metadata slots and alignment must be checked before resizing.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--target-profile", type=Path, required=True)
    parser.add_argument("--model", default="SM-A315F")
    parser.add_argument("--lp-report", type=Path, help="Exact Samsung FUS super-extraction-report.json (stock reference geometry)")
    parser.add_argument("--system-partition-limit-bytes", type=int, help="Exact operator-supplied target logical System size in bytes; overrides only the current System limit, not LP group geometry")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.image.is_symlink() or args.target_profile.is_symlink() or (args.lp_report and args.lp_report.is_symlink()):
        parser.error("image, target profile and LP report must not be symlinks")
    if not args.image.is_file():
        parser.error("system image must be a regular file")
    try:
        profile_data = json.loads(args.target_profile.read_text(encoding="utf-8"))
        if not isinstance(profile_data, dict):
            raise ValueError("target profile root must be an object")
        lp_report = None
        if args.lp_report:
            lp_report = json.loads(args.lp_report.read_text(encoding="utf-8"))
            if not isinstance(lp_report, dict):
                raise ValueError("LP report root must be an object")
        report = assess(args.image, profile_data, args.model, lp_report, args.system_partition_limit_bytes)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

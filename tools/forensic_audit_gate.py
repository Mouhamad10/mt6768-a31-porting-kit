#!/usr/bin/env python3
"""Summarize A31 forensic audit reports and fail CI on incomplete/failed policy validation.
Operator-supplied resized-device capacity is an explicit assumption, never live-device proof.

A green audit workflow means the required static checks completed. It does not mean
the GSI is bootable, flash-ready, or compatible with the target vendor.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def assess(
    sepolicy: dict[str, Any],
    pair: dict[str, Any],
    vintf: dict[str, Any],
    bridge: dict[str, Any],
    capacity: dict[str, Any],
) -> dict[str, Any]:
    policy_status = str(sepolicy.get("status", "MISSING"))
    returncode = sepolicy.get("returncode")
    output_size = sepolicy.get("output_policy_size", 0)
    assumed = bool(sepolicy.get("kernel_version_assumed", False))
    compatible = sepolicy.get("target_kernel_policy_compatible")

    host_compile_passed = returncode == 0 and isinstance(output_size, int) and output_size > 0
    if policy_status == "PASS":
        policy_result = "PASS_EXACT_FCM"
    elif policy_status == "PASS_ASSUMED_POLICY_VERSION":
        policy_result = "PASS_ASSUMED_VERSION"
    elif policy_status == "TARGET_KERNEL_FEATURE_INCOMPATIBLE" and host_compile_passed:
        policy_result = "HOST_COMPILE_PASS_TARGET_FEATURE_INCOMPATIBLE"
    elif policy_status == "TARGET_KERNEL_FEATURE_UNVERIFIED" and host_compile_passed:
        policy_result = "HOST_COMPILE_PASS_TARGET_FEATURE_UNVERIFIED"
    elif policy_status == "TARGET_KERNEL_INCOMPATIBLE" and host_compile_passed:
        policy_result = "HOST_COMPILE_PASS_POLICY_VERSION_INCOMPATIBLE"
    else:
        policy_result = "HOST_COMPILE_FAIL" if not host_compile_passed else "TARGET_COMPATIBILITY_FAIL"

    target_feature_compatible = sepolicy.get("target_kernel_feature_compatible") is True
    policy_valid = (
        policy_result in ("PASS_EXACT_FCM", "PASS_ASSUMED_VERSION")
        and target_feature_compatible
        and host_compile_passed
        and compatible is True
    )

    parse_errors = vintf.get("parse_errors", [])
    if isinstance(parse_errors, list):
        parse_error_count = len(parse_errors)
    elif isinstance(parse_errors, dict):
        # vintf_compare.py reports parse errors grouped by source tree.
        parse_error_count = sum(
            len(items) if isinstance(items, list) else int(bool(items))
            for items in parse_errors.values()
        )
    else:
        parse_error_count = int(bool(parse_errors))
    vintf_complete = vintf.get("comparison_complete") is True and parse_error_count == 0
    matrix_report = vintf.get("matrix_compatibility")
    matrix_status = matrix_report.get("status") if isinstance(matrix_report, dict) else None
    vintf_matrix_gate_passed = matrix_status in ("PASS", "PASS_WITH_PARTIAL_COVERAGE")

    bridge_errors = bridge.get("property_read_errors", {})
    if isinstance(bridge_errors, dict):
        bridge_read_error_count = sum(
            len(items) if isinstance(items, list) else int(bool(items))
            for items in bridge_errors.values()
        )
    else:
        bridge_read_error_count = int(bool(bridge_errors))
    bridge_mutations = bridge.get("mutations")
    bridge_mutation_count = len(bridge_mutations) if isinstance(bridge_mutations, list) else None
    bridge_comparison = bridge.get("property_comparison")
    bridge_conflict_keys = sorted(
        key for key, value in bridge_comparison.items()
        if isinstance(value, dict) and value.get("conflict") is True
    ) if isinstance(bridge_comparison, dict) else []
    vendor_bridge_complete = (
        bridge.get("status") == "AUDIT_OR_DRY_RUN"
        and isinstance(bridge_comparison, dict)
        and isinstance(bridge_mutations, list)
        and bridge_mutation_count == 0
        and bridge_read_error_count == 0
    )

    capacity_size = capacity.get("system_image_size_bytes")
    capacity_limit = capacity.get("system_partition_limit_bytes")
    capacity_verified = (
        capacity.get("capacity_verified") is True
        and isinstance(capacity_size, int) and not isinstance(capacity_size, bool) and capacity_size > 0
        and isinstance(capacity_limit, int) and not isinstance(capacity_limit, bool) and capacity_limit > 0
    )
    capacity_fits = (
        capacity_verified
        and capacity.get("fits_current_system_partition") is True
        and capacity.get("status") == "PASS_FIT"
    )
    capacity_oversize = capacity.get("oversize_bytes")
    capacity_evidence_level = capacity.get("capacity_evidence_level")
    capacity_verification_scope = capacity.get("capacity_verification_scope")
    resize_candidate_fits_group = capacity.get("system_partition_resize_candidate_fits_stock_group") is True
    resize_candidate_bytes = capacity.get("system_partition_resize_candidate_bytes")
    resize_growth_bytes = capacity.get("system_partition_resize_growth_bytes")
    resize_group_headroom = capacity.get("system_partition_group_headroom_bytes")
    resize_remaining_headroom = capacity.get("system_partition_group_headroom_after_resize_bytes")
    resize_candidate_status = capacity.get("system_partition_resize_candidate_status")

    target = pair.get("target") if isinstance(pair.get("target"), dict) else {}
    system = pair.get("system") if isinstance(pair.get("system"), dict) else {}
    vendor = pair.get("vendor") if isinstance(pair.get("vendor"), dict) else {}
    variant_mismatch = pair.get("variant_mismatch") is True
    target_identity_valid = (
        target.get("model") == "SM-A315F"
        and str(target.get("kernel", "")) == "4.14.186"
    )
    pair_assessment_complete = (
        all(isinstance(pair.get(key), dict) and bool(pair.get(key))
            for key in ("target", "system", "vendor"))
        and isinstance(pair.get("variant_mismatch"), bool)
        and target_identity_valid
    )

    blockers: list[str] = []
    warnings: list[str] = []
    if not pair_assessment_complete:
        blockers.append("A31 pair assessment is missing or incomplete; target/system/vendor identity cannot be verified.")
    if not vendor_bridge_complete:
        blockers.append(
            "Vendor/System property bridge audit is incomplete: "
            f"status={bridge.get('status')!r}, read_errors={bridge_read_error_count}, "
            f"mutations={bridge_mutation_count!r}."
        )
    if bridge_conflict_keys:
        blockers.append(
            "Vendor/System property comparison found conflicting values for: "
            + ", ".join(bridge_conflict_keys)
            + "."
        )
    if not capacity_verified:
        blockers.append("System image capacity cannot be certified: exact target logical system partition size is missing or invalid.")
    elif capacity_evidence_level == "operator_supplied_not_independently_verified":
        warnings.append("System capacity fit uses an operator-supplied logical partition size; it is not independently verified by live lpdump/blockdev evidence. Flash readiness remains false.")
    elif not capacity_fits and resize_candidate_fits_group:
        warnings.append(
            "The System image exceeds the current logical System partition by "
            f"{capacity_oversize if isinstance(capacity_oversize, int) else max(0, capacity_size - capacity_limit)} bytes, "
            "but the exact stock FUS main-group metadata supports an aligned resize candidate "
            f"of {resize_candidate_bytes} bytes (growth {resize_growth_bytes}; remaining group headroom "
            f"{resize_remaining_headroom}). This is a conditional compatibility pass only: verify live device LP "
            "metadata and active block-device size, perform the resize, then boot-test. This is not flash permission."
        )
    elif not capacity_fits:
        blockers.append(
            "System image exceeds the verified current target logical System partition by "
            f"{capacity_oversize if isinstance(capacity_oversize, int) else max(0, capacity_size - capacity_limit)} bytes."
        )
        if resize_candidate_status == "INSUFFICIENT_STOCK_GROUP_HEADROOM":
            blockers.append(
                "The aligned System resize candidate exceeds the verified stock LP group headroom "
                f"({resize_group_headroom} bytes available)."
            )
    if sepolicy.get("target_kernel_feature_compatible") is False:
        blockers.append("The scanned CIL contains active nlmsg extended-permission rules, but the target kernel lacks netlink_xperm support.")
    elif sepolicy.get("target_kernel_feature_compatible") is None:
        blockers.append("Target SELinux feature compatibility is unverified: netlink_xperm/nlmsg is declared, but active nlmsg allowx references were not proven.")
    cil_features = sepolicy.get("cil_features", {})
    # Unused policycap/declaration tokens are already classified by the corrected
    # scanner. Do not emit the stale "dependency remains unproven" warning when
    # every allowx-family reference is classified and none requires nlmsg.
    if not host_compile_passed:
        blockers.append("Host secilc compilation did not produce a valid policy binary.")
    elif not policy_valid:
        blockers.append("Host compilation completed, but SELinux target-kernel compatibility validation failed.")
    if assumed:
        warnings.append("SELinux policy version 31 was used as an explicit fallback; exact FCM validation is absent.")
    if not vintf_complete:
        blockers.append(f"VINTF comparison is incomplete or has parse errors ({parse_error_count}).")
    if matrix_status == "FAIL":
        blockers.append("VINTF compatibility-matrix assessment found missing required HALs or incompatible versions/transports.")
    elif matrix_status == "INCOMPLETE":
        blockers.append("VINTF compatibility-matrix assessment is incomplete.")
    elif matrix_status not in ("PASS", "PASS_WITH_PARTIAL_COVERAGE"):
        blockers.append(f"VINTF compatibility-matrix assessment is missing or unverified (status={matrix_status!r}).")
    elif matrix_status == "PASS_WITH_PARTIAL_COVERAGE":
        warnings.append("VINTF HAL-level matrix matching passed, but kernel, SEPolicy, VNDK, System SDK, AVB and/or device-matrix coverage remain unverified.")
    if variant_mismatch:
        blockers.append("Vendor fingerprint/model indicates a cross-variant mismatch; do not treat this pair as A315F-compatible.")

    # A variant mismatch is a compatibility blocker, but not an audit-execution
    # failure: this workflow is intended to detect and report such findings.
    execution_failed = (
        not host_compile_passed or not vintf_complete
        or not pair_assessment_complete or not vendor_bridge_complete
    )
    capacity_gate_passed = capacity_verified and (capacity_fits or resize_candidate_fits_group)
    resize_required = capacity_verified and not capacity_fits and resize_candidate_fits_group
    compatibility_gate_passed = (
        policy_valid and pair_assessment_complete and vendor_bridge_complete
        and not bridge_conflict_keys and not variant_mismatch and capacity_gate_passed
        and vintf_matrix_gate_passed
    )
    if execution_failed:
        overall = "AUDIT_FAILED"
    elif not compatibility_gate_passed:
        overall = "AUDIT_COMPLETE_WITH_COMPATIBILITY_BLOCKERS"
    elif warnings:
        overall = "AUDIT_COMPLETE_WITH_ASSUMPTIONS"
    else:
        overall = "AUDIT_COMPLETE"

    return {
        "schema": "a31-forensic-audit-gate-v1",
        "status": overall,
        "ci_gate_passed": not execution_failed and compatibility_gate_passed,
        "audit_execution_passed": not execution_failed,
        "compatibility_gate_passed": compatibility_gate_passed,
        "pair_assessment_complete": pair_assessment_complete,
        "target_identity_valid": target_identity_valid,
        "selinux": {
            "result": policy_result,
            "host_compile_passed": host_compile_passed,
            "source_status": policy_status,
            "kernel_sepolicy_version": sepolicy.get("kernel_sepolicy_version"),
            "kernel_version_assumed": assumed,
            "target_kernel_policy_max": sepolicy.get("target_kernel_policy_max"),
            "target_kernel_policy_compatible": compatible,
            "returncode": returncode,
            "output_policy_size": output_size,
            "target_kernel_feature_compatible": sepolicy.get("target_kernel_feature_compatible"),
            "cil_features": sepolicy.get("cil_features", {}),
            "unsupported_policy_features": sepolicy.get("unsupported_policy_features", []),
            "reason": sepolicy.get("reason"),
            "stderr_tail": (sepolicy.get("stderr") or "")[-3000:],
        },
        "vintf": {
            "comparison_complete": vintf.get("comparison_complete") is True,
            "parse_error_count": parse_error_count,
            "donor_only_entry_count": len(vintf.get("donor_only_entries", []))
            if isinstance(vintf.get("donor_only_entries", []), list) else None,
            "assessment": vintf.get("assessment"),
            "matrix_status": matrix_status,
            "matrix_gate_passed": vintf_matrix_gate_passed,
            "matrix_compatibility": matrix_report,
        },
        "vendor_bridge": {
            "status": bridge.get("status"),
            "property_read_error_count": bridge_read_error_count,
            "mutation_count": bridge_mutation_count,
            "property_conflict_keys": bridge_conflict_keys,
            "property_comparison_key_count": len(bridge_comparison)
            if isinstance(bridge_comparison, dict) else None,
        },
        "system_capacity": {
            "status": capacity.get("status"),
            "capacity_verified": capacity_verified,
            "capacity_evidence_level": capacity_evidence_level,
            "capacity_verification_scope": capacity_verification_scope,
            "system_image_size_bytes": capacity_size if isinstance(capacity_size, int) else None,
            "system_partition_limit_bytes": capacity_limit if isinstance(capacity_limit, int) else None,
            "fits_current_system_partition": capacity_fits,
            "capacity_gate_passed": capacity_gate_passed,
            "resize_required": resize_required,
            "deployment_status": (
                "REQUIRES_LP_RESIZE_AND_LIVE_METADATA_CONFIRMATION"
                if resize_required else "CAPACITY_AUDIT_ONLY"
            ),
            "oversize_bytes": capacity_oversize,
            "flash_ready": capacity.get("flash_ready") is True and capacity_fits and not resize_required,
            "flash_readiness_status": capacity.get("flash_readiness_status"),
            "system_partition_resize_status": capacity.get("system_partition_resize_status"),
            "system_partition_group": capacity.get("system_partition_group"),
            "system_partition_group_maximum_size_bytes": capacity.get("system_partition_group_maximum_size_bytes"),
            "system_partition_group_headroom_bytes": resize_group_headroom,
            "resize_candidate_bytes": resize_candidate_bytes,
            "resize_growth_bytes": resize_growth_bytes,
            "resize_candidate_fits_stock_group": resize_candidate_fits_group,
            "group_headroom_after_resize_bytes": resize_remaining_headroom,
            "resize_candidate_status": resize_candidate_status,
        },
        "pair": {
            "target_model": target.get("model"),
            "kernel": target.get("kernel"),
            "system_sdk": system.get("sdk"),
            "vendor_vndk": vendor.get("vndk"),
            "vendor_fingerprint": vendor.get("fingerprint"),
            "variant_mismatch": variant_mismatch,
            "boot_compatibility": pair.get("boot_compatibility", "NOT_ASSESSED"),
            "flash_readiness": pair.get("flash_readiness", "NOT_ASSESSED"),
        },
        "blockers": blockers,
        "warnings": warnings,
        "important_boundary": (
            "Static audit success is not proof of Android boot, runtime HAL registration, "
            "hardware operation, partition fit, or flash readiness."
        ),
    }


def markdown_report(report: dict[str, Any]) -> str:
    policy, vintf, pair = report["selinux"], report["vintf"], report["pair"]
    bridge = report["vendor_bridge"]
    capacity = report["system_capacity"]
    lines = [
        "## A31 forensic audit result", "",
        f"**Overall:** `{report['status']}`",
        f"**Audit execution:** `{'PASS' if report['audit_execution_passed'] else 'FAIL'}`",
        f"**Compatibility gate:** `{'PASS' if report['compatibility_gate_passed'] else 'FAIL'}`",
        f"**A31 pair assessment:** `{'COMPLETE' if report['pair_assessment_complete'] else 'INCOMPLETE'}`", "",
        "### Split SELinux policy",
        f"- Result: `{policy['result']}` (source status: `{policy['source_status']}`)",
        f"- Host secilc compile: `{'PASS' if policy['host_compile_passed'] else 'FAIL'}`",
        f"- Kernel policy version: `{policy['kernel_sepolicy_version']}`; assumed: `{policy['kernel_version_assumed']}`",
        f"- A31 maximum: `{policy['target_kernel_policy_max']}`; compatible: `{policy['target_kernel_policy_compatible']}`",
        f"- secilc return code: `{policy['returncode']}`; output bytes: `{policy['output_policy_size']}`",
        f"- Target-kernel feature compatibility: `{policy['target_kernel_feature_compatible']}`",
        f"- Unsupported policy features: `{policy['unsupported_policy_features']}`",
        f"- CIL feature evidence: `{policy['cil_features'].get('evidence', [])[:12]}`",
        f"- Reason: {policy['reason'] or 'not provided'}", "",
        "### Vendor / GSI pairing",
        f"- Target: `{pair['target_model']}`; kernel: `{pair['kernel']}`",
        f"- System SDK: `{pair['system_sdk']}`; Vendor VNDK: `{pair['vendor_vndk']}`",
        f"- Vendor fingerprint: `{pair['vendor_fingerprint']}`",
        f"- Cross-variant mismatch: `{pair['variant_mismatch']}`",
        f"- Boot compatibility: `{pair['boot_compatibility']}`; flash readiness: `{pair['flash_readiness']}`", "",
        "### System logical-partition capacity",
        f"- Status: `{capacity['status']}`; verified: `{capacity['capacity_verified']}`",
        f"- Image: `{capacity['system_image_size_bytes']}` bytes; partition: `{capacity['system_partition_limit_bytes']}` bytes",
        f"- Fits current partition: `{capacity['fits_current_system_partition']}`; conditional capacity gate passed: `{capacity['capacity_gate_passed']}`",
        f"- Resize required: `{capacity['resize_required']}`; deployment status: `{capacity['deployment_status']}`",
        f"- Flash-ready: `{capacity['flash_ready']}`; readiness status: `{capacity['flash_readiness_status']}`; oversize: `{capacity['oversize_bytes']}` bytes",
        f"- Resize status: `{capacity['system_partition_resize_status']}`",
        f"- Stock LP group: `{capacity['system_partition_group']}`; group maximum: `{capacity['system_partition_group_maximum_size_bytes']}` bytes",
        f"- Group headroom: `{capacity['system_partition_group_headroom_bytes']}` bytes; aligned resize candidate: `{capacity['resize_candidate_bytes']}` bytes",
        f"- Resize growth: `{capacity['resize_growth_bytes']}` bytes; candidate fits stock group: `{capacity['resize_candidate_fits_stock_group']}`; remaining group headroom: `{capacity['group_headroom_after_resize_bytes']}` bytes",
        f"- Resize candidate status: `{capacity['resize_candidate_status']}`",
        "",
        "### Vendor/System property bridge",
        f"- Status: `{bridge['status']}`; readable: `{bridge['property_read_error_count'] == 0}`",
        f"- Property read errors: `{bridge['property_read_error_count']}`; mutations: `{bridge['mutation_count']}`",
        f"- Conflicting property keys: `{bridge['property_conflict_keys']}`",
        "",
        "### VINTF static comparison",
        f"- Complete: `{vintf['comparison_complete']}`; parse errors: `{vintf['parse_error_count']}`",
        f"- Donor-only entries: `{vintf['donor_only_entry_count']}`",
    ]
    if report["blockers"]:
        lines += ["", "### Compatibility / execution blockers"] + [f"- {item}" for item in report["blockers"]]
    if report["warnings"]:
        lines += ["", "### Warnings"] + [f"- {item}" for item in report["warnings"]]
    lines += ["", f"> {report['important_boundary']}"]
    if policy["stderr_tail"]:
        lines += ["", "<details><summary>secilc diagnostic tail</summary>", "", "\x60\x60\x60text",
                  policy["stderr_tail"], "\x60\x60\x60", "</details>"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sepolicy", type=Path, required=True)
    parser.add_argument("--pair", type=Path, required=True)
    parser.add_argument("--vintf", type=Path, required=True)
    parser.add_argument("--bridge", type=Path, required=True)
    parser.add_argument("--capacity", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args(argv)
    try:
        report = assess(
            load_json(args.sepolicy), load_json(args.pair),
            load_json(args.vintf), load_json(args.bridge), load_json(args.capacity),
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"A31 forensic audit gate: {exc}", file=sys.stderr)
        return 2
    rendered = markdown_report(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(rendered, encoding="utf-8")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as stream:
            stream.write(rendered)
    print(rendered)
    return 0 if report["ci_gate_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

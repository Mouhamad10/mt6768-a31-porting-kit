#!/usr/bin/env python3
"""Evidence-gated A31 vendor <-> GSI bridge.

This tool works on extracted/mounted trees only. It never patches ELF/DEX/BPF,
SELinux policy, VINTF instances, fstab mount topology, or deletes vendor files.
The only automatic vendor mutation is a missing media_profiles_vendor.xml copy,
and only when the GSI explicitly references that exact path and the donor XML
is present and well-formed. All other findings remain report-only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import patch_transaction as tx


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_file(root: Path, rel: str) -> Path | None:
    p = root / rel
    try:
        cur = root
        for part in Path(rel).parts:
            cur = cur / part
            if cur.is_symlink():
                return None
        resolved = p.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file():
            return None
        return resolved
    except (OSError, ValueError):
        return None


def read_props(root: Path) -> tuple[dict[str, list[dict]], list[str]]:
    values: dict[str, list[dict]] = {}
    errors = []
    for p in root.rglob("build.prop"):
        if p.is_symlink() or not p.is_file():
            continue
        try:
            for no, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
                if not line or line.lstrip().startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values.setdefault(key.strip(), []).append(
                    {"file": str(p.relative_to(root)), "line": no, "value": value.strip()}
                )
        except OSError as exc:
            errors.append(f"{p}: {exc}")
    return values, errors


def audit_fstab(vendor: Path, system: Path) -> list[dict]:
    findings = []
    for p in vendor.rglob("fstab*"):
        if p.is_symlink() or not p.is_file():
            continue
        try:
            for no, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                cols = stripped.split()
                if len(cols) >= 3 and cols[1] in ("/product", "/system_ext", "/vendor"):
                    mountpoint = cols[1]
                    findings.append({
                        "file": str(p.relative_to(vendor)), "line": no,
                        "mountpoint": mountpoint, "entry": stripped,
                        "system_tree_path_exists": (system / mountpoint.lstrip("/")).exists(),
                        "action": "review_only",
                        "reason": "fstab topology must be reconciled with LP metadata and first-stage mount order; no automatic edits"
                    })
        except OSError:
            continue
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--vendor-root", required=True, type=Path)
    ap.add_argument("--system-root", required=True, type=Path)
    ap.add_argument("--report", default="vendor-gsi-bridge-report.json")
    ap.add_argument("--transaction-report", type=Path)
    ap.add_argument("--backup-dir", type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    report_path = Path(args.report)
    transaction_report = args.transaction_report or report_path.with_suffix(".transaction.json")
    backup_dir = args.backup_dir or report_path.with_name(report_path.stem + ".backups")
    fatal_error = None
    vendor = args.vendor_root.resolve(strict=True)
    system = args.system_root.resolve(strict=True)
    if not vendor.is_dir() or not system.is_dir():
        ap.error("vendor-root and system-root must be extracted directories")

    vprops, verr = read_props(vendor)
    sprops, serr = read_props(system)
    selected = ("ro.build.version.sdk", "ro.vendor.api_level", "ro.vndk.version",
                "ro.product.device", "ro.product.model", "ro.build.fingerprint")
    prop_comparison = {}
    for key in selected:
        prop_comparison[key] = {
            "vendor": vprops.get(key, []),
            "system": sprops.get(key, []),
            "conflict": bool(vprops.get(key) and sprops.get(key) and
                             {x["value"] for x in vprops[key]} != {x["value"] for x in sprops[key]})
        }

    fstab = audit_fstab(vendor, system)
    default0 = []
    for p in vendor.rglob("*.xml"):
        if p.is_symlink() or not p.is_file() or "vintf" not in str(p).lower():
            continue
        try:
            raw = p.read_text(errors="replace")
            if "<instance>default0</instance>" in raw:
                default0.append({"file": str(p.relative_to(vendor)),
                                 "count": raw.count("<instance>default0</instance>"),
                                 "action": "review_only",
                                 "reason": "historical ColorOS fix is not proof that this A31 vendor's C2 instance is invalid"})
        except OSError:
            continue

    mutations = []
    gsi_props_files = [p for p in system.rglob("build.prop") if p.is_file() and not p.is_symlink()]
    references_media_profiles = []
    for p in gsi_props_files:
        try:
            for no, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
                if line.strip() == "media.settings.xml=/vendor/etc/media_profiles_vendor.xml":
                    references_media_profiles.append({"file": str(p.relative_to(system)), "line": no})
        except OSError:
            continue

    donor = safe_file(vendor, "etc/media_profiles_V1_0.xml")
    destination = vendor / "etc/media_profiles_vendor.xml"
    media_action = "not_needed"
    media_reason = "No explicit GSI reference to /vendor/etc/media_profiles_vendor.xml was found."
    if references_media_profiles:
        if destination.exists() or destination.is_symlink():
            media_action = "already_present"
            media_reason = "The referenced vendor file already exists; no overwrite is allowed."
        elif donor is None:
            media_action = "blocked"
            media_reason = "The expected donor /vendor/etc/media_profiles_V1_0.xml is absent or unsafe."
        else:
            try:
                ET.parse(donor)
            except (ET.ParseError, OSError) as exc:
                media_action = "blocked"
                media_reason = f"Donor XML validation failed; no file was copied: {exc}"
            else:
                if args.apply:
                    try:
                        report_path.parent.mkdir(parents=True, exist_ok=True)
                        plan = {"schema_version": 1, "operations": [{
                            "action": "copy",
                            "source": "etc/media_profiles_V1_0.xml",
                            "target": "etc/media_profiles_vendor.xml",
                            "source_sha256": sha256(donor)
                        }]}
                        with tempfile.TemporaryDirectory(prefix="vendor-media-plan-", dir=str(report_path.parent)) as tmp:
                            plan_path = Path(tmp) / "plan.json"
                            plan_path.write_text(json.dumps(plan))
                            tx.execute(plan_path, vendor, vendor, transaction_report, backup_dir, True)
                        mutations.append({
                            "operation": "transactional_copy",
                            "source": "etc/media_profiles_V1_0.xml",
                            "destination": "etc/media_profiles_vendor.xml",
                            "source_sha256": sha256(donor),
                            "result_sha256": sha256(destination),
                            "transaction_report": str(transaction_report),
                            "backup_dir": str(backup_dir),
                            "reason": "GSI explicitly references the missing vendor media profile path; donor XML parses successfully"
                        })
                        media_action = "applied"
                        media_reason = "Copied the validated vendor media profile through the hash-gated transaction engine; rollback removes the new file."
                    except (OSError, ValueError, RuntimeError) as exc:
                        media_action = "blocked"
                        media_reason = f"Vendor patch transaction failed and no further changes will be attempted: {exc}"
                        fatal_error = str(exc)
                else:
                    media_action = "eligible_dry_run"
                    media_reason = "Exact GSI property reference and valid donor XML found; rerun with --apply to copy."

    policy_files = [str(p.relative_to(vendor)) for p in vendor.rglob("*.cil") if p.is_file() and not p.is_symlink()]
    system_policy = [str(p.relative_to(system)) for p in system.rglob("*.cil") if p.is_file() and not p.is_symlink()]
    report = {
        "schema": "a31-vendor-gsi-bridge-v1",
        "target": "SM-A315F / MT6768 / Samsung Android 12 vendor baseline",
        "mode": "apply" if args.apply else "dry-run",
        "vendor_root": str(vendor), "system_root": str(system),
        "property_comparison": prop_comparison,
        "property_read_errors": {"vendor": verr, "system": serr},
        "fstab_mounts": fstab,
        "vintf_default0_candidates": default0,
        "media_profiles": {
            "gsi_explicit_references": references_media_profiles,
            "donor_present": donor is not None,
            "destination_present_after_run": destination.is_file(),
            "status": media_action, "reason": media_reason
        },
        "selinux_policy_inventory": {
            "vendor_cil_count": len(policy_files), "vendor_cil": policy_files[:300],
            "system_cil_count": len(system_policy), "system_cil": system_policy[:300],
            "status": "inventory_only",
            "reason": "Policy merge/compile requires matching vendor policy version, kernel policy capabilities and secilc validation."
        },
        "mutations": mutations,
        "blocked_automatic_changes": [
            "No fstab mount was commented or changed to nofail.",
            "No VINTF instance, property context, SELinux rule, HAL, ELF, DEX, BPF object or package was removed or patched.",
            "No system_ext merge, vendor API/VNDK substitution or APEX graft was attempted."
        ],
        "status": "PATCHED" if mutations else ("NO_SAFE_MUTATION" if args.apply else "AUDIT_OR_DRY_RUN")
    }
    report["transaction_report"] = str(transaction_report) if transaction_report.is_file() else None
    report["backup_dir"] = str(backup_dir) if backup_dir.is_dir() else None
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "media_profiles": media_action,
                      "fstab_findings": len(fstab), "vintf_default0_candidates": len(default0),
                      "property_conflicts": sum(x["conflict"] for x in prop_comparison.values()),
                      "mutations": len(mutations), "report": args.report}, indent=2))
    return 2 if fatal_error else 0


if __name__ == "__main__":
    raise SystemExit(main())

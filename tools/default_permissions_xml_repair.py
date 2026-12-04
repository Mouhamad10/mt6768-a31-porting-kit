#!/usr/bin/env python3
"""Hash-gated, semantics-preserving repairs for two verified One UI 9.5 permission XML files.

Default mode is dry-run. Only the exact source SHA-256 values below are eligible.
The only edits are a missing final '>' and two stray leading hyphens. No permission
node, package name, attribute or grant is added, removed or changed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

REPAIRS = {
    "system/etc/default-permissions/default-permissions-com.samsung.android.simagent.xml": {
        "sha256": "6798c12f9d88aa308dffc2b196a39354ddcbc0570ee7a4c64974b2a7f1a3cfa3",
        "kind": "append_closing_angle",
    },
    "system/etc/default-permissions/default-permissions-com.samsung.petservice.xml": {
        "sha256": "6cc1956eee6c4d39170e061010249d53babb5c3b9b5514f6ee0a4cffb69a6fa5",
        "kind": "remove_two_leading_hyphens_and_normalize_standalone",
    },
}

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def permission_nodes(data: bytes) -> list[bytes]:
    return re.findall(rb"<permission\b[^>]*?/>", data, flags=re.S)

def exception_packages(data: bytes) -> list[bytes]:
    return re.findall(rb"<exception\b[^>]*?\bpackage=[\"']([^\"']+)[\"']", data, flags=re.S)

def parse_xml(data: bytes) -> tuple[bool, str | None]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        return False, str(exc)
    return root.tag == "exceptions", None if root.tag == "exceptions" else f"unexpected root tag: {root.tag}"

def _remove_exact_line_prefixes(data: bytes) -> tuple[bytes, int]:
    lines = data.splitlines(keepends=True)
    output = []
    changed = 0
    for line in lines:
        if line.endswith(b"\r\n"):
            body, ending = line[:-2], b"\r\n"
        elif line.endswith(b"\r") or line.endswith(b"\n"):
            body, ending = line[:-1], line[-1:]
        else:
            body, ending = line, b""
        prefix_len = len(body) - len(body.lstrip(b" \t"))
        prefix, rest = body[:prefix_len], body[prefix_len:]
        if rest.startswith(b"-<exceptions>"):
            rest = rest[1:]
            changed += 1
        elif rest.startswith(b"-<exception "):
            rest = rest[1:]
            changed += 1
        output.append(prefix + rest + ending)
    return b"".join(output), changed

def expected_patch(relative: str, original: bytes) -> bytes:
    kind = REPAIRS[relative]["kind"]
    if kind == "append_closing_angle":
        trimmed = len(original.rstrip(b"\r\n"))
        if not original[:trimmed].endswith(b"</exceptions"):
            raise ValueError("expected truncated </exceptions token at end of file")
        return original[:trimmed] + b">" + original[trimmed:]
    if kind == "remove_two_leading_hyphens_and_normalize_standalone":
        patched, count = _remove_exact_line_prefixes(original)
        if count != 2:
            raise ValueError(f"expected exactly two stray tag-prefix hyphens, found {count}")
        patched, declaration_count = re.subn(
            rb'standalone="true"', b'standalone="yes"', patched
        )
        if declaration_count != 1:
            raise ValueError(f"expected one standalone=\"true\" declaration, found {declaration_count}")
        return patched
    raise ValueError(f"unknown repair kind: {kind}")

def _safe_path(root: Path, relative: str) -> Path:
    path = root / relative
    current = root
    for part in Path(relative).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"symlink path component is forbidden: {current}")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise ValueError(f"path escapes System root: {relative}")
    if not resolved.is_file():
        raise ValueError(f"not a regular file: {relative}")
    return resolved

def _atomic_write(path: Path, data: bytes, metadata_source: Path) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=".default-permissions-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        source_stat = metadata_source.stat()
        os.chown(temp_name, source_stat.st_uid, source_stat.st_gid)
        shutil.copystat(metadata_source, temp_name, follow_symlinks=False)
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise

def repair(system_root: Path, apply: bool = False, backup_dir: Path | None = None) -> dict:
    root = system_root.resolve(strict=True)
    if system_root.is_symlink() or not root.is_dir():
        raise ValueError("System root must be a real directory, not a symlink")
    if apply and backup_dir is None:
        raise ValueError("--backup-dir is required with --apply")
    report = {
        "schema": "a31-default-permissions-xml-repair-v1",
        "system_root": str(root),
        "mode": "apply" if apply else "dry_run",
        "read_only": not apply,
        "mutations": [],
        "files": [],
    }
    for relative, spec in REPAIRS.items():
        candidate = root / relative
        if not candidate.exists() and not candidate.is_symlink():
            report["files"].append({"path": relative, "status": "NOT_PRESENT"})
            continue
        try:
            path = _safe_path(root, relative)
            original = path.read_bytes()
        except (OSError, ValueError) as exc:
            report["files"].append({"path": relative, "status": "BLOCKED", "reason": str(exc)})
            continue
        source_hash = digest(original)
        valid, parse_error = parse_xml(original)
        if valid:
            report["files"].append({"path": relative, "status": "ALREADY_VALID", "sha256": source_hash})
            continue
        if source_hash != spec["sha256"]:
            report["files"].append({
                "path": relative, "status": "HASH_MISMATCH_REVIEW_REQUIRED",
                "sha256": source_hash, "expected_sha256": spec["sha256"],
                "parse_error": parse_error,
            })
            continue
        try:
            patched = expected_patch(relative, original)
        except ValueError as exc:
            report["files"].append({"path": relative, "status": "PATCH_PRECONDITION_FAILED", "sha256": source_hash, "reason": str(exc)})
            continue
        valid_after, parse_error_after = parse_xml(patched)
        if not valid_after:
            report["files"].append({"path": relative, "status": "POSTCONDITION_FAILED", "reason": parse_error_after})
            continue
        if permission_nodes(original) != permission_nodes(patched):
            report["files"].append({"path": relative, "status": "SEMANTIC_DIFF", "reason": "permission elements changed"})
            continue
        if exception_packages(original) != exception_packages(patched):
            report["files"].append({"path": relative, "status": "SEMANTIC_DIFF", "reason": "exception package list changed"})
            continue
        new_hash = digest(patched)
        row = {
            "path": relative, "status": "WOULD_REPAIR" if not apply else "APPLIED",
            "source_sha256": source_hash, "output_sha256": new_hash,
            "source_size_bytes": len(original), "output_size_bytes": len(patched),
            "permission_node_count": len(permission_nodes(patched)),
            "exception_packages": [x.decode("utf-8", "replace") for x in exception_packages(patched)],
            "change": spec["kind"],
        }
        if apply:
            backup_root = backup_dir.resolve()
            backup_path = backup_root / relative
            if backup_path.exists() or backup_path.is_symlink():
                row["status"] = "BACKUP_EXISTS_BLOCKED"
                row["reason"] = str(backup_path)
                report["files"].append(row)
                continue
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup_path, follow_symlinks=False)
            try:
                _atomic_write(path, patched, path)
                actual = path.read_bytes()
                if digest(actual) != new_hash or not parse_xml(actual)[0]:
                    raise RuntimeError("post-write hash/XML verification failed")
                report["mutations"].append({"path": relative, "backup": str(backup_path), "source_sha256": source_hash, "output_sha256": new_hash})
            except Exception as exc:
                _atomic_write(path, original, path)
                row["status"] = "ROLLED_BACK"
                row["reason"] = str(exc)
                report["files"].append(row)
                continue
        report["files"].append(row)
    statuses = [x["status"] for x in report["files"]]
    if any(s in ("BLOCKED", "PATCH_PRECONDITION_FAILED", "POSTCONDITION_FAILED", "SEMANTIC_DIFF", "BACKUP_EXISTS_BLOCKED", "ROLLED_BACK") for s in statuses):
        report["status"] = "REVIEW_REQUIRED"
    elif any(s == "HASH_MISMATCH_REVIEW_REQUIRED" for s in statuses):
        report["status"] = "REVIEW_REQUIRED"
    elif any(s in ("WOULD_REPAIR", "APPLIED") for s in statuses):
        report["status"] = "DRY_RUN_READY" if not apply else "REPAIRS_APPLIED"
    else:
        report["status"] = "NO_CHANGES"
    report["read_only"] = len(report["mutations"]) == 0
    return report

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system-root", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--apply", action="store_true", help="apply only exact-hash, semantics-preserving repairs")
    args = parser.parse_args()
    try:
        result = repair(args.system_root, args.apply, args.backup_dir)
    except (OSError, ValueError) as exc:
        result = {"schema": "a31-default-permissions-xml-repair-v1", "status": "FAIL", "reason": str(exc), "mutations": []}
        args.report.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps({"status": result["status"], "reason": result["reason"]}, indent=2))
        return 2
    args.report.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"status": result["status"], "files": result["files"], "mutations": result["mutations"]}, indent=2))
    return 0 if result["status"] != "FAIL" else 2

if __name__ == "__main__":
    raise SystemExit(main())

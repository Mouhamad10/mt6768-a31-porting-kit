#!/usr/bin/env python3
"""Hash-gated, rollback-capable file patch transactions for extracted Android trees.

Plans are JSON. Default mode is dry-run; --apply is required to mutate files.
All paths are relative to explicit roots, symlinks are rejected, and every
mutation requires a SHA-256 precondition. No ELF/DEX/BPF/SELinux semantics are
inferred by this tool: callers must provide validated exact-file evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rooted(root: Path, relative: str, *, must_exist: bool) -> Path:
    rel = PurePosixPath(relative)
    if not relative or rel.is_absolute() or any(p in ("", ".", "..") for p in rel.parts):
        raise ValueError(f"unsafe relative path: {relative!r}")
    candidate = root
    for part in rel.parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise ValueError(f"symlink path component is forbidden: {relative}")
    resolved = candidate.resolve(strict=must_exist)
    if not resolved.is_relative_to(root):
        raise ValueError(f"path escapes root: {relative}")
    return resolved


def require_hash(path: Path, expected: str, label: str) -> str:
    if not isinstance(expected, str) or len(expected) != 64:
        raise ValueError(f"{label}: expected_sha256 must be 64 hex characters")
    actual = sha256(path)
    if actual.lower() != expected.lower():
        raise ValueError(f"{label}: SHA-256 mismatch (expected {expected}, got {actual})")
    return actual


def atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".patch-txn-", dir=destination.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        shutil.copy2(source, temp)
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)


def atomic_bytes(destination: Path, data: bytes, metadata_source: Path) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=".patch-txn-", dir=destination.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        shutil.copystat(metadata_source, temp, follow_symlinks=False)
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)


def load_plan(path: Path) -> dict[str, Any]:
    plan = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict) or plan.get("schema_version") != 1:
        raise ValueError("plan must be an object with schema_version=1")
    operations = plan.get("operations")
    if not isinstance(operations, list) or not operations:
        raise ValueError("plan.operations must be a non-empty list")
    seen: set[str] = set()
    for index, op in enumerate(operations):
        if not isinstance(op, dict) or op.get("action") not in {"copy", "replace_text", "delete"}:
            raise ValueError(f"operation {index}: unsupported action")
        target = op.get("target")
        if not isinstance(target, str) or target in seen:
            raise ValueError(f"operation {index}: missing or duplicate target")
        seen.add(target)
    return plan


def prepare_operation(op: dict[str, Any], source_root: Path, target_root: Path) -> dict[str, Any]:
    action = op["action"]
    target = rooted(target_root, op["target"], must_exist=action != "copy")
    if action == "copy":
        source = rooted(source_root, op.get("source", ""), must_exist=True)
        if not source.is_file() or target.exists():
            raise ValueError(f"copy requires a regular source and absent destination: {op['target']}")
        before = require_hash(source, op.get("source_sha256", ""), "copy source")
        return {"action": action, "target": target, "source": source,
                "before_sha256": None, "after_bytes": source.read_bytes(),
                "source_sha256": before}
    if not target.is_file():
        raise ValueError(f"target is not a regular file: {op['target']}")
    before = require_hash(target, op.get("expected_sha256", ""), op["target"])
    if action == "replace_text":
        old = op.get("old_text")
        new = op.get("new_text")
        expected_count = op.get("expected_matches", 1)
        if not isinstance(old, str) or not old or not isinstance(new, str):
            raise ValueError("replace_text requires non-empty old_text and string new_text")
        if not isinstance(expected_count, int) or expected_count < 1:
            raise ValueError("expected_matches must be a positive integer")
        raw = target.read_bytes()
        try:
            text = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError(f"replace_text target is not UTF-8: {op['target']}") from exc
        count = text.count(old)
        if count != expected_count:
            raise ValueError(f"{op['target']}: expected {expected_count} exact matches, found {count}")
        after = text.replace(old, new).encode("utf-8")
    else:
        after = None
    after_hash = hashlib.sha256(after).hexdigest() if after is not None else None
    expected_after = op.get("expected_output_sha256")
    if expected_after and after_hash != expected_after.lower():
        raise ValueError(f"{op['target']}: output SHA-256 mismatch")
    return {"action": action, "target": target, "source": None,
            "before_sha256": before, "after_bytes": after,
            "after_sha256": after_hash}


def execute(plan_path: Path, source_root: Path, target_root: Path,
            report_path: Path, backup_dir: Path, apply: bool) -> dict[str, Any]:
    plan = load_plan(plan_path)
    source_root = source_root.resolve(strict=True)
    target_root = target_root.resolve(strict=True)
    if not source_root.is_dir() or not target_root.is_dir():
        raise ValueError("source-root and target-root must be directories")
    prepared = [prepare_operation(op, source_root, target_root) for op in plan["operations"]]
    report: dict[str, Any] = {
        "schema_version": 1, "mode": "apply" if apply else "dry_run",
        "plan": str(plan_path), "operations": [], "status": "validated",
        "rollback": "not_needed"
    }
    if not apply:
        report["operations"] = [
            {"action": p["action"], "target": str(p["target"]),
             "before_sha256": p["before_sha256"],
             "after_sha256": p.get("after_sha256") or p.get("source_sha256"),
             "status": "would_apply"}
            for p in prepared
        ]
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report

    backup_dir.mkdir(parents=True, exist_ok=False)
    completed: list[dict[str, Any]] = []
    try:
        for index, item in enumerate(prepared):
            target = item["target"]
            backup = None
            if item["action"] != "copy":
                backup = backup_dir / f"{index:04d}-{target.name}.bak"
                shutil.copy2(target, backup)
            if item["action"] == "copy":
                atomic_copy(item["source"], target)
            elif item["action"] == "replace_text":
                atomic_bytes(target, item["after_bytes"], target)
            elif item["action"] == "delete":
                target.unlink()
            after_hash = sha256(target) if target.exists() else None
            entry = {"action": item["action"], "target": str(target),
                     "backup": str(backup) if backup else None,
                     "before_sha256": item["before_sha256"],
                     "after_sha256": after_hash}
            # Record the mutation before checking its postcondition so a failed
            # postcondition also rolls back the just-modified target.
            completed.append(entry)
            expected = item.get("after_sha256") or item.get("source_sha256")
            if item["action"] != "delete" and after_hash != expected:
                raise ValueError(f"postcondition failed for {target}")
        report["operations"] = [{**entry, "status": "applied"} for entry in completed]
        report["status"] = "applied"
        report["rollback"] = "available"
    except Exception as exc:
        for entry in reversed(completed):
            target = Path(entry["target"])
            if entry["action"] == "copy":
                target.unlink(missing_ok=True)
            elif entry["backup"]:
                atomic_copy(Path(entry["backup"]), target)
        report["operations"] = [{**entry, "status": "rolled_back"} for entry in completed]
        report["status"] = "failed_rolled_back"
        report["error"] = str(exc)
        report["rollback"] = "executed"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        raise RuntimeError(f"transaction failed and rollback was attempted: {exc}") from exc
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def rollback(report_path: Path, target_root: Path, backup_dir: Path) -> dict[str, Any]:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("status") != "applied" or report.get("rollback") != "available":
        raise ValueError("report is not an applied transaction with available rollback")
    root = target_root.resolve(strict=True)
    backup_root = backup_dir.resolve(strict=True)
    entries = report.get("operations", [])
    prepared = []
    # Validate the entire rollback set first. A stale target or damaged backup
    # must not leave a half-restored tree.
    for entry in reversed(entries):
        target_raw = Path(entry["target"])
        if not target_raw.is_absolute() or not target_raw.is_relative_to(root):
            raise ValueError("report target escapes target-root")
        relative = target_raw.relative_to(root).as_posix()
        target = rooted(root, relative, must_exist=False)
        action = entry["action"]
        if action == "copy":
            if target.exists() and sha256(target) != entry["after_sha256"]:
                raise ValueError(f"refusing rollback: target changed since apply: {target}")
            prepared.append((action, target, None))
            continue
        backup = Path(entry["backup"])
        if not backup.is_absolute() or not backup.is_relative_to(backup_root) or not backup.is_file():
            raise ValueError("missing or unsafe rollback backup")
        if sha256(backup) != entry["before_sha256"]:
            raise ValueError(f"rollback backup hash mismatch: {backup}")
        if action == "replace_text":
            if not target.is_file() or sha256(target) != entry["after_sha256"]:
                raise ValueError(f"refusing rollback: target changed since apply: {target}")
        elif action == "delete":
            if target.exists():
                raise ValueError(f"refusing rollback: deleted target was recreated: {target}")
        prepared.append((action, target, backup))
    for action, target, backup in prepared:
        if action == "copy":
            target.unlink(missing_ok=True)
        else:
            atomic_copy(backup, target)
    report["status"] = "rolled_back"
    report["rollback"] = "completed"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--source-root", type=Path, required=True)
    run.add_argument("--target-root", type=Path, required=True)
    run.add_argument("--report", type=Path, required=True)
    run.add_argument("--backup-dir", type=Path, required=True)
    run.add_argument("--apply", action="store_true", help="mutate files; default is dry-run")
    undo = sub.add_parser("rollback")
    undo.add_argument("--report", type=Path, required=True)
    undo.add_argument("--target-root", type=Path, required=True)
    undo.add_argument("--backup-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "run":
            result = execute(args.plan, args.source_root, args.target_root,
                             args.report, args.backup_dir, args.apply)
        else:
            result = rollback(args.report, args.target_root, args.backup_dir)
        print(json.dumps({"status": result["status"], "operations": len(result.get("operations", [])),
                          "report": str(args.report)}, indent=2))
        return 0
    except Exception as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())

# CI trigger marker: keep System and Lumi Vendor validation workflows independently runnable.

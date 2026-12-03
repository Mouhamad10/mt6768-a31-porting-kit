#!/usr/bin/env python3
"""Build a read-only system_ext-to-system merge plan.

This tool never copies or modifies files. It inventories collisions, metadata,
symlinks, VINTF and file_contexts evidence so a later merge can be reviewed.
"""
import argparse
import json
import os
import pathlib
import posixpath
import sys
import xml.etree.ElementTree as ET

try:
    from .tree_metadata import snapshot
except ImportError:
    from tree_metadata import snapshot

SCHEMA = "a31-system-ext-merge-plan-v1"
FILE_CONTEXT_CANDIDATES = (
    "etc/selinux/plat_file_contexts",
    "etc/selinux/system_ext_file_contexts",
    "etc/selinux/file_contexts",
    "system_ext/etc/selinux/plat_file_contexts",
    "system_ext/etc/selinux/system_ext_file_contexts",
    "system_ext/etc/selinux/file_contexts",
)


def _safe_root(value, label):
    path = pathlib.Path(value)
    if path.is_symlink():
        raise ValueError(f"{label} root must not be a symlink")
    resolved = path.resolve()
    if not resolved.is_dir():
        raise ValueError(f"{label} root must be a directory")
    return resolved


def _safe_prefix(value):
    prefix = pathlib.PurePosixPath(value)
    if prefix.is_absolute() or not prefix.parts or any(
        part in ("", ".", "..") for part in prefix.parts
    ):
        raise ValueError("target_relative_prefix must be a clean relative path")
    return prefix.as_posix()


def _target_ancestors(prefix, rel):
    parts = pathlib.PurePosixPath(prefix, rel).parts
    for index in range(1, len(parts)):
        yield pathlib.PurePosixPath(*parts[:index]).as_posix()


def _symlink_escapes(rel, target):
    if target.startswith("/"):
        return True
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(rel), target))
    return resolved == ".." or resolved.startswith("../")


def _file_context_evidence(target_root, tree_items):
    found = []
    for relative in FILE_CONTEXT_CANDIDATES:
        item = tree_items.get(relative)
        if not item or item.get("type") != "file":
            continue
        parts = pathlib.PurePosixPath(relative).parts
        blocked_parent = any(
            tree_items.get(pathlib.PurePosixPath(*parts[:index]).as_posix(), {}).get("type") != "directory"
            for index in range(1, len(parts))
        )
        if blocked_parent:
            continue
        path = target_root / relative
        record = {"path": relative, "bytes": item.get("size"), "mentions_system_ext": False}
        if record["bytes"] <= 16 * 1024 * 1024:
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
                record["mentions_system_ext"] = "system_ext" in content
            except OSError as exc:
                record["read_error"] = str(exc)
        else:
            record["read_error"] = "file exceeds 16 MiB inspection limit"
        found.append(record)
    return found


def _vintf_evidence(root, items, base_prefix=""):
    records = []
    for relative, item in items.items():
        if relative == "." or item.get("type") != "file":
            continue
        path = pathlib.PurePosixPath(relative)
        if "vintf" not in path.parts:
            continue
        full = root / pathlib.Path(relative)
        record = {"path": (base_prefix + relative), "size": item.get("size")}
        if full.suffix.lower() == ".xml":
            try:
                tree = ET.parse(full)
                record["xml_root"] = tree.getroot().tag
                record["xml_parse"] = "PASS"
            except (ET.ParseError, OSError) as exc:
                record["xml_parse"] = "FAIL"
                record["error"] = str(exc)
        records.append(record)
    return records


def build_plan(source_tree, target_system_tree, profile_data, model="SM-A315F"):
    source_root = _safe_root(source_tree, "system_ext source")
    target_root = _safe_root(target_system_tree, "target system")
    if source_root == target_root or source_root in target_root.parents or target_root in source_root.parents:
        raise ValueError("source and target trees must not overlap")

    profiles = profile_data.get("profiles", {})
    profile = profiles.get(model)
    if not isinstance(profile, dict):
        raise ValueError(f"target profile not found: {model}")
    merge_config = profile.get("system_ext_merge")
    if not isinstance(merge_config, dict):
        raise ValueError(f"profile {model} has no evidence-backed system_ext merge configuration")
    if profile.get("system_ext_layout") != "merged_under_system":
        raise ValueError(f"profile {model} does not declare system_ext merged under system")
    if "system_ext" in profile.get("logical_partitions", []):
        raise ValueError("profile declares a separate system_ext partition; merge plan is not applicable")
    if merge_config.get("automatic_merge_allowed") is not False:
        raise ValueError("system_ext merge profile must explicitly keep automatic merge disabled")
    prefix = _safe_prefix(merge_config.get("target_relative_prefix", ""))

    source = snapshot(source_root)
    target = snapshot(target_root)
    source_items = source["items"]
    target_items = target["items"]
    plan_entries = []
    counts = {
        "copy_candidate": 0,
        "create_directory_candidate": 0,
        "directory_merge_candidate": 0,
        "identical_skip_candidate": 0,
        "metadata_review": 0,
        "symlink_review": 0,
        "conflict": 0,
        "blocked_special": 0,
        "blocked_parent_symlink": 0,
        "replace_compat_symlink_review": 0,
    }

    prefix_item = target_items.get(prefix)
    compat_symlink = bool(
        prefix_item
        and prefix_item.get("type") == "symlink"
        and prefix_item.get("target") == "/system_ext"
    )
    for relative, source_item in source_items.items():
        target_relative = prefix if relative == "." else f"{prefix}/{relative}"
        if relative == ".":
            target_item = target_items.get(target_relative)
            if target_item is None:
                action = "create_directory_candidate"
                reason = "target system_ext directory is absent"
            elif target_item.get("type") == "symlink" and compat_symlink:
                action = "replace_compat_symlink_review"
                reason = (
                    "recognized AOSP /system/system_ext -> /system_ext compatibility symlink; "
                    "replacement with a directory requires explicit manual approval"
                )
            elif target_item.get("type") != "directory":
                action = "conflict"
                reason = f"target prefix is {target_item.get('type')}, not a directory"
            else:
                fields = ("mode", "uid", "gid", "mtime_ns", "xattrs")
                changed = [field for field in fields if source_item.get(field) != target_item.get(field)]
                action = "metadata_review" if changed else "directory_merge_candidate"
                reason = "root directory metadata differs: " + ", ".join(changed) if changed else "both roots are directories"
            plan_entries.append({
                "source": relative, "target": target_relative,
                "type": "directory", "action": action, "reason": reason,
            })
            counts[action] += 1
            continue

        parent_link = next(
            (parent for parent in _target_ancestors(prefix, relative)
             if target_items.get(parent, {}).get("type") == "symlink"
             and not (compat_symlink and parent == prefix)),
            None,
        )
        if parent_link:
            action = "blocked_parent_symlink"
            reason = f"target path traverses symlink ancestor: {parent_link}"
            counts[action] += 1
            plan_entries.append({
                "source": relative, "target": target_relative,
                "type": source_item.get("type"), "action": action, "reason": reason,
            })
            continue

        target_item = target_items.get(target_relative)
        source_type = source_item.get("type")
        if source_type in ("char_device", "block_device", "fifo", "socket", "unknown"):
            action, reason = "blocked_special", f"unsupported source entry type: {source_type}"
        elif source_type == "symlink":
            action = "symlink_review"
            link_target = source_item.get("target", "")
            reason = "symlink relocation requires manual path review"
            if _symlink_escapes(relative, link_target):
                reason += "; link is absolute or escapes the source tree"
            if target_item and target_item.get("type") == "symlink" and target_item.get("target") == link_target:
                reason += "; target already has the same link"
        elif target_item is None:
            action = "copy_candidate" if source_type == "file" else "create_directory_candidate"
            reason = "target path is absent"
        elif source_type == "directory" and target_item.get("type") == "directory":
            action, reason = "directory_merge_candidate", "both entries are directories"
        elif source_type == "file" and target_item.get("type") == "file":
            if source_item.get("sha256") == target_item.get("sha256"):
                fields = ("mode", "uid", "gid", "xattrs")
                changed = [field for field in fields if source_item.get(field) != target_item.get(field)]
                if changed:
                    action = "metadata_review"
                    reason = "file contents match but metadata differs: " + ", ".join(changed)
                else:
                    action, reason = "identical_skip_candidate", "content and key metadata match"
            else:
                action, reason = "conflict", "same path has different file content"
        else:
            action = "conflict"
            reason = f"source {source_type} conflicts with target {target_item.get('type')}"
        counts[action] += 1
        plan_entries.append({
            "source": relative, "target": target_relative,
            "type": source_type, "size": source_item.get("size"),
            "sha256": source_item.get("sha256"),
            "symlink_target": source_item.get("target"),
            "source_xattrs": sorted(source_item.get("xattrs", {}).keys()),
            "target_type": target_item.get("type") if target_item else None,
            "action": action, "reason": reason,
        })

    source_vintf = _vintf_evidence(source_root, source_items, prefix + "/")
    target_vintf = _vintf_evidence(target_root, target_items)
    source_file_contexts = _file_context_evidence(source_root, source_items)
    file_contexts = _file_context_evidence(target_root, target_items)
    source_selinux_xattrs = sum(
        1 for item in source_items.values()
        if "security.selinux" in item.get("xattrs", {})
    )
    source_symlinks = [
        {"path": rel, "target": item.get("target"), "escapes_source": _symlink_escapes(rel, item.get("target", ""))}
        for rel, item in source_items.items()
        if item.get("type") == "symlink"
    ]
    external_hardlinks = source.get("external_hardlinks", [])
    conflicts = (
        counts["conflict"] + counts["blocked_special"]
        + counts["blocked_parent_symlink"] + len(external_hardlinks)
    )
    return {
        "schema": SCHEMA,
        "status": "BLOCKED" if conflicts else "REVIEW_REQUIRED",
        "target_model": model,
        "target_layout": profile.get("system_ext_layout"),
        "source_tree": str(source_root),
        "target_system_tree": str(target_root),
        "target_relative_prefix": prefix,
        "automatic_apply_allowed": False,
        "source_entries": len(source_items),
        "target_entries": len(target_items),
        "summary": counts,
        "source_hardlink_groups": source.get("hardlink_groups", []),
        "source_external_hardlinks": external_hardlinks,
        "source_symlinks": source_symlinks,
        "target_prefix_compat_symlink": {
            "present": compat_symlink,
            "target": prefix_item.get("target") if compat_symlink else None,
            "action": "MANUAL_REPLACEMENT_REVIEW" if compat_symlink else "NONE",
        },
        "source_selinux_xattr_entries": source_selinux_xattrs,
        "source_file_contexts": source_file_contexts,
        "target_file_contexts": file_contexts,
        "source_vintf_files": source_vintf,
        "target_vintf_files": target_vintf,
        "plan": plan_entries,
        "required_manual_gates": [
            "Review internal and external hard-link groups; external hardlinks block the plan.",
            "Validate every source symlink against the final A31 runtime path.",
            "Reconcile source SELinux xattrs with the target system/system_ext file_contexts and policy; this tool does not relabel.",
            "Compare donor and target file_contexts rules; this planner only inventories candidate files and searches for system_ext mentions.",
            "Review VINTF manifests and compatibility matrices semantically; XML parsing alone is not a compatibility check.",
            "Review ELF dependencies, linker namespaces, init services and duplicate registrations.",
            "Re-run filesystem metadata and image integrity checks after any later manual merge.",
        ],
        "limitations": [
            "Read-only planning only; no files are copied, removed, relabeled or overwritten.",
            "A REVIEW_REQUIRED plan is not permission to apply the merge automatically.",
            "A BLOCKED plan contains path/type/content conflicts that must be resolved first.",
            "AOSP's system_ext placement rule is profile evidence, not proof that donor contents are compatible with this target.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system_ext_tree")
    parser.add_argument("target_system_tree")
    parser.add_argument("--model", default="SM-A315F")
    parser.add_argument("--profiles", default=str(pathlib.Path(__file__).resolve().parents[1] / "gsi" / "target_profiles.json"))
    parser.add_argument("--report", default="system-ext-merge-plan.json")
    args = parser.parse_args()
    try:
        profile_data = json.loads(pathlib.Path(args.profiles).read_text(encoding="utf-8"))
        report = build_plan(args.system_ext_tree, args.target_system_tree, profile_data, args.model)
        report_path = pathlib.Path(args.report)
        if report_path.is_symlink():
            raise ValueError("report path must not be a symlink")
        report_resolved = report_path.resolve()
        if any(
            report_resolved == root or root in report_resolved.parents
            for root in (pathlib.Path(args.system_ext_tree).resolve(), pathlib.Path(args.target_system_tree).resolve())
        ):
            raise ValueError("report path must be outside both source and target trees")
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({
            "status": report["status"],
            "source_entries": report["source_entries"],
            "copy_candidates": report["summary"]["copy_candidate"],
            "conflicts": report["summary"]["conflict"],
            "report": str(report_path),
            "automatic_apply_allowed": False,
        }, indent=2))
        return 0 if report["status"] == "REVIEW_REQUIRED" else 1
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

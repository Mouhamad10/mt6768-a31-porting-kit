#!/usr/bin/env python3
"""Read-only audit of a separate system_ext tree before merging it under system.

This tool never copies, deletes, relabels, or modifies either input tree. It
produces a conflict and manual-review plan only.
"""
import argparse
import hashlib
import json
import os
import pathlib
import stat
import sys
import xml.etree.ElementTree as ET

SENSITIVE_ROOTS = {
    "etc/selinux": "SELinux policy, mapping and file-context integration",
    "etc/vintf": "VINTF manifest/matrix merge and duplicate HAL instance review",
    "etc/init": "init service/property/action conflict review",
    "framework": "framework/DEX compatibility and boot classpath review",
    "lib": "32-bit ELF dependency and ABI review",
    "lib64": "64-bit ELF dependency and ABI review",
    "app": "APK/package and permission conflict review",
    "priv-app": "privileged permission allowlist and package conflict review",
    "bin": "native executable and linker namespace review",
}


def _sha256(path):
    digest = hashlib.sha256()
    with pathlib.Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _xattrs(path):
    values = {}
    try:
        names = os.listxattr(path, follow_symlinks=False)
        for name in sorted(names):
            raw = os.getxattr(path, name, follow_symlinks=False)
            if len(raw) > 1024 * 1024:
                raise OSError(f"xattr {name} exceeds 1 MiB audit limit")
            values[name] = raw.hex()
        return values, None
    except (OSError, NotImplementedError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _kind(mode):
    if stat.S_ISDIR(mode):
        return "directory"
    if stat.S_ISREG(mode):
        return "file"
    if stat.S_ISLNK(mode):
        return "symlink"
    return "special"


def _entry(root, rel):
    path = root if rel == "." else root / pathlib.PurePosixPath(rel)
    st = path.lstat()
    kind = _kind(st.st_mode)
    attrs, attr_error = _xattrs(path)
    item = {
        "path": rel, "type": kind, "mode": stat.S_IMODE(st.st_mode),
        "uid": st.st_uid, "gid": st.st_gid, "mtime_ns": st.st_mtime_ns,
        "xattrs": attrs, "xattrs_error": attr_error,
    }
    if kind == "file":
        item.update({"size_bytes": st.st_size, "sha256": _sha256(path)})
    elif kind == "symlink":
        item["target"] = os.readlink(path)
    elif kind == "special":
        item["device"] = st.st_rdev
    return item


def _walk(root):
    yield _entry(root, ".")
    stack = [(root, pathlib.PurePosixPath("."))]
    while stack:
        directory, rel_dir = stack.pop()
        with os.scandir(directory) as scan:
            children = sorted(scan, key=lambda item: item.name)
        for child in children:
            rel = pathlib.PurePosixPath(child.name) if str(rel_dir) == "." else rel_dir / child.name
            rel_text = rel.as_posix()
            path = directory / child.name
            item = _entry(root, rel_text)
            yield item
            if item["type"] == "directory":
                stack.append((path, rel))


def _safe_prefix(value):
    path = pathlib.PurePosixPath(value)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("target-prefix must be a clean relative path")
    return path


def _safe_destination(root, prefix, rel):
    current = root
    parts = list(prefix.parts)
    if rel != ".":
        parts.extend(pathlib.PurePosixPath(rel).parts)
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"destination path traverses symlink: {current.relative_to(root)}")
    resolved = current.resolve(strict=False)
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("destination path escapes system tree")
    return current


def _metadata_fields(source, destination):
    fields = ("type", "mode", "uid", "gid", "mtime_ns", "xattrs")
    return [field for field in fields if source.get(field) != destination.get(field)]


def _vintf_inventory(root, side, target_prefix=None):
    results, errors = [], []
    bases = [("etc/vintf", root / "etc" / "vintf")]
    if side == "system" and target_prefix:
        bases.append((f"{target_prefix}/etc/vintf", root / target_prefix / "etc" / "vintf"))
    for relative_base, base in bases:
        if not base.is_dir() or _path_has_symlink_ancestor(root, relative_base):
            continue
        for path in sorted(base.rglob("*.xml")):
            rel = path.relative_to(root).as_posix()
            if _path_has_symlink_ancestor(root, rel) or path.is_symlink() or not path.is_file():
                continue
            try:
                tree = ET.parse(path)
            except (ET.ParseError, OSError) as exc:
                errors.append({"side": side, "path": rel, "error": str(exc)})
                continue
            for hal in tree.getroot().iter("hal"):
                def child_text(name):
                    node = hal.find(name)
                    return (node.text or "").strip() if node is not None else ""
                name = child_text("name")
                transport = child_text("transport")
                versions = [((node.text or "").strip()) for node in hal.findall("version")]
                interfaces = []
                for interface in hal.findall("interface"):
                    iface_name = interface.findtext("name", default="").strip()
                    for instance in interface.findall("instance"):
                        interfaces.append((iface_name, (instance.text or "").strip()))
                fqnames = [((node.text or "").strip()) for node in hal.findall("fqname")]
                results.append({
                    "side": side, "path": rel, "name": name,
                    "transport": transport, "versions": versions,
                    "interfaces": interfaces, "fqnames": fqnames,
                })
    return results, errors


def _path_has_symlink_ancestor(root, relative, include_final=True):
    parts = pathlib.PurePosixPath(relative).parts
    limit = len(parts) if include_final else max(0, len(parts) - 1)
    current = pathlib.Path(root)
    for part in parts[:limit]:
        current = current / part
        try:
            if current.is_symlink():
                return True
        except OSError:
            return True
    return False


def _selinux_lsm_available():
    return pathlib.Path("/sys/fs/selinux/enforce").exists()


def _hardlink_audit(root):
    by_inode = {}
    link_counts = {}
    for base, dirs, files in os.walk(root, topdown=True, followlinks=False):
        for name in files:
            path = pathlib.Path(base) / name
            try:
                st = path.lstat()
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
                rel = path.relative_to(root).as_posix()
                key = (st.st_dev, st.st_ino)
                by_inode.setdefault(key, []).append(rel)
                link_counts[key] = st.st_nlink
    groups = []
    external = []
    for key, paths in by_inode.items():
        paths = sorted(paths)
        if len(paths) > 1:
            groups.append(paths)
        if link_counts[key] > len(paths):
            external.append({"paths": paths, "unseen_link_count": link_counts[key] - len(paths)})
    return sorted(groups), sorted(external, key=lambda item: item["paths"])


def _file_context_inventory(root, target_prefix=None):
    candidates = [
        "etc/selinux/plat_file_contexts",
        "etc/selinux/system_ext_file_contexts",
        "etc/selinux/file_contexts",
    ]
    if target_prefix:
        candidates.extend(
            f"{target_prefix}/etc/selinux/{name}"
            for name in ("plat_file_contexts", "system_ext_file_contexts", "file_contexts")
        )
    found = []
    for relative in candidates:
        if _path_has_symlink_ancestor(root, relative):
            continue
        path = pathlib.Path(root) / relative
        try:
            st = path.lstat()
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        record = {"path": relative, "size_bytes": st.st_size, "mentions_system_ext": False}
        if st.st_size <= 16 * 1024 * 1024:
            try:
                record["mentions_system_ext"] = "system_ext" in path.read_text(
                    encoding="utf-8", errors="ignore"
                )
            except OSError as exc:
                record["read_error"] = str(exc)
        else:
            record["read_error"] = "file exceeds 16 MiB inspection limit"
        found.append(record)
    return found


def _vintf_identity_keys(item):
    keys = set()
    name = item.get("name", "")
    transport = item.get("transport", "")
    for interface, instance in item.get("interfaces", []):
        keys.add((name, transport, interface, instance))
    for fqname in item.get("fqnames", []):
        canonical = fqname.split("::")[-1]
        keys.add((name, transport, canonical, ""))
    if not keys and name:
        keys.add((name, transport, "*", ""))
    return keys


def audit(system_tree, system_ext_tree, target_prefix, target_profile=None, device=None):
    system = pathlib.Path(system_tree)
    system_ext = pathlib.Path(system_ext_tree)
    if system.is_symlink() or system_ext.is_symlink():
        raise ValueError("input trees must not be symlinks")
    system = system.resolve()
    system_ext = system_ext.resolve()
    if not system.is_dir() or not system_ext.is_dir():
        raise ValueError("both input trees must be existing directories")
    if system == system_ext or system in system_ext.parents or system_ext in system.parents:
        raise ValueError("system and system_ext trees must not overlap")
    prefix = _safe_prefix(target_prefix)

    profile = None
    if target_profile:
        data = json.loads(pathlib.Path(target_profile).read_text())
        profiles = data.get("profiles", {})
        if device not in profiles:
            raise ValueError("target profile does not contain the requested device")
        profile = profiles[device]
        if profile.get("system_ext_layout") != "merged_under_system":
            raise ValueError("target profile does not declare system_ext merged under system")
        if "system_ext" in profile.get("logical_partitions", []):
            raise ValueError("target profile declares a separate system_ext partition")
        merge_config = profile.get("system_ext_merge")
        if not isinstance(merge_config, dict):
            raise ValueError("target profile has no system_ext merge placement evidence")
        if merge_config.get("automatic_merge_allowed") is not False:
            raise ValueError("target profile must keep automatic system_ext merge disabled")
        if merge_config.get("target_relative_prefix") != prefix.as_posix():
            raise ValueError("target-prefix does not match the target profile's verified system_ext prefix")

    prefix_path = system / prefix
    compat_prefix_symlink = prefix_path.is_symlink() and os.readlink(prefix_path) == "/system_ext"
    source_entries = list(_walk(system_ext))
    destination_entries = {}
    plan, conflicts, metadata_review, incomplete = [], [], [], []
    selinux_lsm_available = _selinux_lsm_available()
    if not selinux_lsm_available:
        incomplete.append({
            "path": "<host>",
            "source": "SELinux LSM is not mounted on this host; security.selinux xattrs may not be visible",
            "destination": None,
        })
    for item in source_entries:
        if item.get("xattrs_error"):
            incomplete.append({
                "path": item["path"], "source": item.get("xattrs_error"),
                "destination": None,
            })
    source_hardlink_groups, source_external_hardlinks = _hardlink_audit(system_ext)
    for hardlink in source_external_hardlinks:
        conflicts.append({
            "path": ", ".join(hardlink["paths"]),
            "reason": "source files have hardlinks outside the system_ext tree; a merge cannot preserve the complete hardlink group",
            "unseen_link_count": hardlink["unseen_link_count"],
        })
    for source in source_entries:
        rel = source["path"]
        destination_rel = (prefix / pathlib.PurePosixPath(rel)).as_posix()
        if compat_prefix_symlink:
            if rel == ".":
                action = "replace_compat_symlink_review"
            elif source["type"] == "symlink":
                action = "symlink_review"
            elif source["type"] == "special":
                conflicts.append({"path": rel, "reason": "special files are not eligible for automatic merge"})
                continue
            else:
                action = "copy_new_after_manual_symlink_replacement"
            plan.append({
                "source": rel, "destination": destination_rel, "action": action,
                "reason": "AOSP /system/system_ext -> /system_ext compatibility symlink must be replaced manually before any copy",
                "symlink_target": source.get("target"),
            })
            continue
        try:
            dest_path = _safe_destination(system, prefix, rel)
        except ValueError as exc:
            conflicts.append({"path": rel, "reason": str(exc)})
            continue
        if source["type"] == "special":
            conflicts.append({"path": rel, "reason": "special files are not eligible for automatic merge"})
            continue
        if source["type"] == "symlink":
            target = source.get("target", "")
            escapes = target.startswith("/") or pathlib.PurePosixPath(
                os.path.normpath(os.path.join(os.path.dirname(rel), target))
            ).is_absolute() or os.path.normpath(os.path.join(os.path.dirname(rel), target)).startswith("../")
            plan.append({
                "source": rel, "destination": destination_rel,
                "action": "symlink_review",
                "symlink_target": target, "escapes_source": escapes,
            })
            continue
        if not dest_path.exists() and not dest_path.is_symlink():
            plan.append({"source": rel, "destination": destination_rel,
                         "action": "copy_new"})
            continue
        try:
            dest = _entry(system, (prefix / pathlib.PurePosixPath(rel)).as_posix())
        except (OSError, ValueError) as exc:
            conflicts.append({"path": rel, "reason": f"cannot safely inspect destination: {exc}"})
            continue
        destination_entries[rel] = dest
        if source["type"] == "special" or dest["type"] == "special":
            conflicts.append({"path": rel, "reason": "special files are not eligible for automatic merge"})
            continue
        if source["type"] != dest["type"]:
            conflicts.append({"path": rel, "reason": f"type mismatch: {source['type']} vs {dest['type']}"})
            continue
        if source["type"] == "file" and source.get("sha256") != dest.get("sha256"):
            conflicts.append({"path": rel, "reason": "file content differs"})
            continue
        if source["type"] == "symlink" and source.get("target") != dest.get("target"):
            conflicts.append({"path": rel, "reason": "symlink target differs"})
            continue
        differences = _metadata_fields(source, dest)
        if source.get("xattrs_error") or dest.get("xattrs_error"):
            incomplete.append({"path": rel, "source": source.get("xattrs_error"),
                               "destination": dest.get("xattrs_error")})
        if differences:
            metadata_review.append({"path": rel, "fields": differences})
            action = "metadata_review"
        else:
            action = "already_identical" if source["type"] != "directory" else "merge_directory"
        plan.append({"source": rel, "destination": (prefix / pathlib.PurePosixPath(rel)).as_posix(),
                     "action": action})

    system_vintf, system_vintf_errors = _vintf_inventory(system, "system", prefix.as_posix())
    ext_vintf, ext_vintf_errors = _vintf_inventory(system_ext, "system_ext")
    existing_keys = {}
    for item in system_vintf:
        for key in _vintf_identity_keys(item):
            existing_keys.setdefault(key, []).append(item)
    duplicate_vintf = []
    for item in ext_vintf:
        overlaps = []
        for key in _vintf_identity_keys(item):
            overlaps.extend(existing_keys.get(key, []))
        unique = {entry["path"]: entry for entry in overlaps}
        if unique:
            duplicate_vintf.append({
                "system_ext": item, "system": list(unique.values()),
                "reason": "same VINTF HAL name/transport/interface/instance exists in both trees; compare versions and ownership",
            })

    source_file_contexts = _file_context_inventory(system_ext)
    target_file_contexts = _file_context_inventory(system, prefix.as_posix())
    sensitive = []
    for item in source_entries:
        rel = item["path"]
        for path, reason in SENSITIVE_ROOTS.items():
            if rel == path or rel.startswith(path + "/"):
                sensitive.append({"path": rel, "category": reason})
                break

    review_actions = {
        "metadata_review", "symlink_review", "replace_compat_symlink_review",
        "copy_new_after_manual_symlink_replacement",
    }
    readiness_reasons = []
    if conflicts:
        readiness_reasons.append("blocking_path_type_content_or_external_hardlink_conflicts")
    if metadata_review:
        readiness_reasons.append("filesystem_metadata_differences")
    if incomplete:
        readiness_reasons.append("incomplete_xattr_audit")
    if duplicate_vintf:
        readiness_reasons.append("duplicate_vintf_hal_identity")
    if system_vintf_errors or ext_vintf_errors:
        readiness_reasons.append("vintf_xml_parse_errors")
    if any(item.get("action") in review_actions for item in plan):
        readiness_reasons.append("symlink_or_metadata_relocation_review")
    if sensitive:
        readiness_reasons.append("sensitive_subsystem_paths_present")
    if not target_file_contexts or not any(item.get("mentions_system_ext") for item in target_file_contexts):
        readiness_reasons.append("target_file_contexts_missing_or_without_system_ext_rules")
    elif source_file_contexts or target_file_contexts:
        readiness_reasons.append("file_contexts_mapping_requires_semantic_validation")
    if source_hardlink_groups:
        readiness_reasons.append("internal_hardlink_groups_require_preservation_review")
    if conflicts:
        merge_readiness = "BLOCKED"
    elif readiness_reasons:
        merge_readiness = "REVIEW_REQUIRED"
    else:
        merge_readiness = "MANUAL_VALIDATION_REQUIRED"
    readiness_reasons.append("automatic_merge_apply_is_disabled_until_target_policy_and_runtime_validation")

    report = {
        "schema": "a31-system-ext-merge-audit-v1",
        "status": "AUDIT_ONLY_NOT_APPLIED",
        "merge_readiness": merge_readiness,
        "merge_readiness_reasons": readiness_reasons,
        "target_device": device,
        "target_prefix": prefix.as_posix(),
        "target_profile_layout": profile.get("system_ext_layout") if profile else None,
        "source_entry_count": len(source_entries),
        "planned_new_entries": sum(x["action"] == "copy_new" for x in plan),
        "already_identical_entries": sum(x["action"] == "already_identical" for x in plan),
        "merge_directories": sum(x["action"] == "merge_directory" for x in plan),
        "metadata_review_count": len(metadata_review),
        "blocking_conflict_count": len(conflicts),
        "xattr_audit_incomplete_count": len(incomplete),
        "source_hardlink_group_count": len(source_hardlink_groups),
        "source_external_hardlink_count": len(source_external_hardlinks),
        "source_hardlink_groups": source_hardlink_groups,
        "source_external_hardlinks": source_external_hardlinks,
        "source_file_contexts": source_file_contexts,
        "target_file_contexts": target_file_contexts,
        "vintf_hal_count_system": len(system_vintf),
        "vintf_hal_count_system_ext": len(ext_vintf),
        "duplicate_vintf_count": len(duplicate_vintf),
        "vintf_parse_error_count": len(system_vintf_errors) + len(ext_vintf_errors),
        "plan": plan,
        "blocking_conflicts": conflicts,
        "metadata_review": metadata_review,
        "xattr_audit_incomplete": incomplete,
        "host_selinux_lsm_available": selinux_lsm_available,
        "duplicate_vintf": duplicate_vintf,
        "vintf_parse_errors": system_vintf_errors + ext_vintf_errors,
        "sensitive_paths_requiring_subsystem_validation": sensitive,
        "required_manual_validation": [
            "Confirm target system_ext mount/merge path from the exact A31 fstab and image layout.",
            "Compile merged SELinux policy and validate file_contexts labels with the exact target policy.",
            "Resolve VINTF manifest/matrix conflicts and validate HAL instances against A31 vendor.",
            "Check init service/property conflicts and ELF/DEX dependencies before building.",
            "Review source internal hardlink groups and external hardlinks; external hardlinks cannot be preserved by a simple tree copy.",
            "Preserve mode, uid/gid, timestamps, symlinks, hardlinks and security xattrs in any later apply step.",
            *(
                ["Verify security.selinux labels on an SELinux-enabled host or by image-level xattr inspection; this host cannot guarantee their visibility."]
                if not selinux_lsm_available else []
            ),
        ],
        "automatic_apply_allowed": False,
        "source_trees_modified": False,
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system_tree")
    parser.add_argument("system_ext_tree")
    parser.add_argument("--target-prefix", required=True,
                        help="explicit path inside system tree (for A31 historical trees, commonly system_ext)")
    parser.add_argument("--target-profile")
    parser.add_argument("--device")
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    try:
        report = audit(args.system_tree, args.system_ext_tree, args.target_prefix,
                       args.target_profile, args.device)
        report_path = pathlib.Path(args.report)
        if report_path.is_symlink():
            raise ValueError("report path must not be a symlink")
        report_resolved = report_path.resolve()
        system_root = pathlib.Path(args.system_tree).resolve()
        ext_root = pathlib.Path(args.system_ext_tree).resolve()
        if any(report_resolved == root or root in report_resolved.parents for root in (system_root, ext_root)):
            raise ValueError("report path must be outside both input trees")
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        print(json.dumps(report, indent=2))
        return 0
    except Exception as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

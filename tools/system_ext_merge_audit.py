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


def _vintf_inventory(root, side):
    results, errors = [], []
    base = root / "etc" / "vintf"
    if not base.is_dir() or base.is_symlink():
        return results, errors
    for path in sorted(base.rglob("*.xml")):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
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
    for source in source_entries:
        rel = source["path"]
        destination_rel = (prefix / pathlib.PurePosixPath(rel)).as_posix()
        if compat_prefix_symlink:
            action = "replace_compat_symlink_review" if rel == "." else "copy_new_after_manual_symlink_replacement"
            plan.append({
                "source": rel, "destination": destination_rel, "action": action,
                "reason": "AOSP /system/system_ext -> /system_ext compatibility symlink must be replaced manually before any copy",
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

    system_vintf, system_vintf_errors = _vintf_inventory(system, "system")
    ext_vintf, ext_vintf_errors = _vintf_inventory(system_ext, "system_ext")
    existing_keys = {}
    for item in system_vintf:
        key = (item["name"], item["transport"], tuple(item["versions"]),
               tuple(item["interfaces"]), tuple(item["fqnames"]))
        existing_keys.setdefault(key, []).append(item)
    duplicate_vintf = []
    for item in ext_vintf:
        key = (item["name"], item["transport"], tuple(item["versions"]),
               tuple(item["interfaces"]), tuple(item["fqnames"]))
        if key in existing_keys:
            duplicate_vintf.append({
                "system_ext": item, "system": existing_keys[key],
                "reason": "same VINTF HAL identity exists in both trees; review before merge",
            })

    sensitive = []
    for item in source_entries:
        rel = item["path"]
        for path, reason in SENSITIVE_ROOTS.items():
            if rel == path or rel.startswith(path + "/"):
                sensitive.append({"path": rel, "category": reason})
                break

    report = {
        "schema": "a31-system-ext-merge-audit-v1",
        "status": "AUDIT_ONLY_NOT_APPLIED",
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
        "vintf_hal_count_system": len(system_vintf),
        "vintf_hal_count_system_ext": len(ext_vintf),
        "duplicate_vintf_count": len(duplicate_vintf),
        "vintf_parse_error_count": len(system_vintf_errors) + len(ext_vintf_errors),
        "plan": plan,
        "blocking_conflicts": conflicts,
        "metadata_review": metadata_review,
        "xattr_audit_incomplete": incomplete,
        "duplicate_vintf": duplicate_vintf,
        "vintf_parse_errors": system_vintf_errors + ext_vintf_errors,
        "sensitive_paths_requiring_subsystem_validation": sensitive,
        "required_manual_validation": [
            "Confirm target system_ext mount/merge path from the exact A31 fstab and image layout.",
            "Compile merged SELinux policy and validate file_contexts labels with the exact target policy.",
            "Resolve VINTF manifest/matrix conflicts and validate HAL instances against A31 vendor.",
            "Check init service/property conflicts and ELF/DEX dependencies before building.",
            "Preserve mode, uid/gid, timestamps, symlinks, hardlinks and security xattrs in any later apply step.",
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
        pathlib.Path(args.report).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        print(json.dumps(report, indent=2))
        return 0
    except Exception as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Snapshot and compare Android tree content plus filesystem metadata.

The manifest includes file hashes, file types, modes, numeric ownership,
timestamps, symlink targets, hard-link groups, and every readable xattr
(including security.selinux and security.capability). It is a verification
tool, not a metadata repair tool.
"""
import argparse
import base64
import collections
import hashlib
import json
import os
import pathlib
import stat
import sys

SCHEMA = "a31-tree-metadata-v1"


def sha256_file(path):
    digest = hashlib.sha256()
    with pathlib.Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def xattrs(path):
    result = {}
    for name in sorted(os.listxattr(path, follow_symlinks=False)):
        value = os.getxattr(path, name, follow_symlinks=False)
        result[name] = base64.b64encode(value).decode("ascii")
    return result


def describe_item(path, st):
    if stat.S_ISLNK(st.st_mode):
        kind = "symlink"
    elif stat.S_ISREG(st.st_mode):
        kind = "file"
    elif stat.S_ISDIR(st.st_mode):
        kind = "directory"
    elif stat.S_ISCHR(st.st_mode):
        kind = "char_device"
    elif stat.S_ISBLK(st.st_mode):
        kind = "block_device"
    elif stat.S_ISFIFO(st.st_mode):
        kind = "fifo"
    elif stat.S_ISSOCK(st.st_mode):
        kind = "socket"
    else:
        kind = "unknown"
    item = {
        "type": kind,
        "file_type_bits": stat.S_IFMT(st.st_mode),
        "mode": stat.S_IMODE(st.st_mode),
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime_ns": st.st_mtime_ns,
        "xattrs": xattrs(path),
    }
    if kind == "file":
        item["size"] = st.st_size
        item["sha256"] = sha256_file(path)
    elif kind == "symlink":
        item["target"] = os.readlink(path)
    elif kind in ("char_device", "block_device"):
        item["rdev"] = st.st_rdev
    return item, kind


def copy_root_metadata(source, destination):
    source = pathlib.Path(source)
    destination = pathlib.Path(destination)
    source_st = os.lstat(source)
    destination_st = os.lstat(destination)
    if not stat.S_ISDIR(source_st.st_mode) or not stat.S_ISDIR(destination_st.st_mode):
        raise ValueError("copy-root requires two real directories")
    source_attrs = xattrs(source)
    destination_names = set(os.listxattr(destination, follow_symlinks=False))
    for name in destination_names - set(source_attrs):
        os.removexattr(destination, name, follow_symlinks=False)
    os.chown(destination, source_st.st_uid, source_st.st_gid, follow_symlinks=False)
    os.chmod(destination, stat.S_IMODE(source_st.st_mode), follow_symlinks=False)
    for name, encoded in source_attrs.items():
        os.setxattr(destination, name, base64.b64decode(encoded), follow_symlinks=False)
    os.utime(destination, ns=(source_st.st_atime_ns, source_st.st_mtime_ns), follow_symlinks=False)


def snapshot(root):
    root = pathlib.Path(root).resolve()
    if not root.is_dir():
        raise ValueError("tree root must be a directory")
    items = {}
    inode_paths = collections.defaultdict(list)
    inode_links = {}
    root_st = os.lstat(root)
    items["."], _ = describe_item(root, root_st)
    for base, dirs, files in os.walk(root, topdown=True, followlinks=False):
        for name in sorted(dirs + files):
            path = pathlib.Path(base) / name
            rel = path.relative_to(root).as_posix()
            st = os.lstat(path)
            items[rel], kind = describe_item(path, st)
            if kind == "file" and st.st_nlink > 1:
                key = (st.st_dev, st.st_ino)
                inode_paths[key].append(rel)
                inode_links[key] = st.st_nlink

    hardlink_groups = []
    external_hardlinks = []
    for key, paths in inode_paths.items():
        paths = sorted(paths)
        if len(paths) > 1:
            hardlink_groups.append(paths)
        if inode_links[key] > len(paths):
            external_hardlinks.append({
                "paths": paths,
                "unseen_link_count": inode_links[key] - len(paths),
            })

    hardlink_groups.sort()
    external_hardlinks.sort(key=lambda item: item["paths"])
    return {
        "schema": SCHEMA,
        "entry_count": len(items),
        "items": dict(sorted(items.items())),
        "hardlink_groups": hardlink_groups,
        "external_hardlinks": external_hardlinks,
        "metadata_scope": [
            "root directory and every descendant entry",
            "content SHA-256 and size",
            "file type and permission/special mode bits",
            "numeric uid/gid",
            "mtime_ns",
            "symlink targets",
            "hard-link relationships",
            "all readable extended attributes",
        ],
    }


def write_json(path, data):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def snapshot_to(root, output):
    root = pathlib.Path(root).resolve()
    output = pathlib.Path(output).resolve()
    if output == root or root in output.parents:
        raise ValueError("manifest output must be outside the source tree")
    data = snapshot(root)
    write_json(output, data)
    print("Snapshot:", data["entry_count"], "entries;", len(data["hardlink_groups"]), "hard-link groups;", output)
    return data


def compare(expected_path, root, report_path):
    expected = json.loads(pathlib.Path(expected_path).read_text(encoding="utf-8"))
    if expected.get("schema") != SCHEMA or not isinstance(expected.get("items"), dict):
        raise ValueError("unsupported or malformed metadata manifest")
    actual = snapshot(root)
    before = expected["items"]
    after = actual["items"]
    missing = sorted(set(before) - set(after))
    extra = sorted(set(after) - set(before))
    changed = []
    for rel in sorted(set(before) & set(after)):
        if before[rel] != after[rel]:
            fields = sorted(
                key for key in set(before[rel]) | set(after[rel])
                if before[rel].get(key) != after[rel].get(key)
            )
            changed.append({"path": rel, "fields": fields})
    hardlinks_match = expected.get("hardlink_groups", []) == actual["hardlink_groups"]
    external_links_match = expected.get("external_hardlinks", []) == actual["external_hardlinks"]
    passed = not (missing or extra or changed or not hardlinks_match or not external_links_match)
    report = {
        "schema": "a31-tree-metadata-comparison-v1",
        "expected_manifest": str(pathlib.Path(expected_path)),
        "actual_root": str(pathlib.Path(root).resolve()),
        "expected_entries": len(before),
        "actual_entries": len(after),
        "missing": missing,
        "extra": extra,
        "changed": changed,
        "hardlink_groups_match": hardlinks_match,
        "external_hardlinks_match": external_links_match,
        "result": "PASS" if passed else "FAIL",
        "limitations": [
            "ctime and atime are intentionally not compared.",
            "Filesystem inode numbers are not compared; hard-link path groups are.",
            "A passing comparison proves equality only for the metadata and content fields recorded here.",
            "This does not prove Android boot compatibility.",
        ],
    }
    write_json(report_path, report)
    print(json.dumps({
        "result": report["result"],
        "expected": report["expected_entries"],
        "actual": report["actual_entries"],
        "missing": len(missing),
        "extra": len(extra),
        "changed": len(changed),
        "hardlinks_match": hardlinks_match,
        "external_links_match": external_links_match,
        "report": str(report_path),
    }, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot")
    snap.add_argument("tree")
    snap.add_argument("output")
    cmp = sub.add_parser("compare")
    cmp.add_argument("expected_manifest")
    cmp.add_argument("tree")
    cmp.add_argument("--report", default="tree-metadata-comparison.json")
    rootcopy = sub.add_parser("copy-root")
    rootcopy.add_argument("source")
    rootcopy.add_argument("destination")
    args = parser.parse_args()
    try:
        if args.command == "snapshot":
            snapshot_to(args.tree, args.output)
        elif args.command == "compare":
            report = compare(args.expected_manifest, args.tree, args.report)
            if report["result"] != "PASS":
                return 1
        else:
            copy_root_metadata(args.source, args.destination)
        return 0
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

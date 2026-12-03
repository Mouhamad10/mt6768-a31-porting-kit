#!/usr/bin/env python3
"""Evidence-first, read-only inventory of an extracted Android system-side tree."""
import argparse
import collections
import hashlib
import json
import pathlib
import re
import subprocess

P = pathlib.Path


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def readelf(path, flag):
    result = subprocess.run(
        ["readelf", flag, str(path)], text=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=30,
    )
    if result.returncode:
        raise RuntimeError("readelf " + flag + " failed: " + result.stderr.strip())
    return result.stdout


def build_file_duplicate_indexes(files, root):
    by_hash = collections.defaultdict(list)
    by_name = collections.defaultdict(list)
    records = []
    for path in files:
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        try:
            digest = sha256_file(path)
            size = path.stat().st_size
        except OSError as exc:
            records.append({"path": rel, "error": str(exc)})
            continue
        item = {"path": rel, "sha256": digest, "size": size}
        by_hash[digest].append(item)
        by_name[path.name].append(item)
    exact = [
        {"sha256": digest, "size": items[0]["size"], "files": sorted(x["path"] for x in items)}
        for digest, items in sorted(by_hash.items()) if len(items) > 1
    ]
    same_name_different_content = []
    for name, items in sorted(by_name.items()):
        hashes = sorted({x["sha256"] for x in items})
        if len(items) > 1 and len(hashes) > 1:
            same_name_different_content.append({
                "basename": name,
                "files": sorted(items, key=lambda x: x["path"]),
                "distinct_content_count": len(hashes),
            })
    return exact, same_name_different_content, records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tree")
    parser.add_argument("--report", default="system-audit.json")
    parser.add_argument("--props-report", default="system-audit.txt")
    args = parser.parse_args()
    root = P(args.tree).resolve()
    if not root.is_dir():
        raise SystemExit("Expected extracted system-side directory")

    files = [p for p in root.rglob("*") if p.is_file() or p.is_symlink()]
    regular_files = [p for p in files if p.is_file() and not p.is_symlink()]
    libs = [p for p in files if p.name.endswith(".so")]
    exact_duplicates, basename_conflicts, hash_errors = build_file_duplicate_indexes(files, root)

    sonames = collections.defaultdict(list)
    elf, errors, props = [], [], []
    init, init_services, init_imports, init_actions = [], [], [], []
    apks, apex, overlays, ldconfig, hal_hints, fstab = [], [], [], [], [], []

    for path in libs:
        rel = path.relative_to(root).as_posix()
        try:
            if path.is_symlink():
                continue
            with path.open("rb") as stream:
                if stream.read(4) != b"\\x7fELF":
                    continue
            dynamic = readelf(path, "-d")
            match = re.search(r"\\(SONAME\\).*\\[(.*?)\\]", dynamic)
            soname = match.group(1) if match else path.name
            needed = re.findall(r"\\(NEEDED\\).*\\[(.*?)\\]", dynamic)
            header = readelf(path, "-h")
            machine = re.search(r"^\\s*Machine:\\s*(.+)$", header, re.M)
            elf_class = re.search(r"^\\s*Class:\\s*(.+)$", header, re.M)
            endian = re.search(r"^\\s*Data:\\s*(.+)$", header, re.M)
            program_headers = readelf(path, "-l")
            interpreter = re.search(r"\\[Requesting program interpreter: (.*?)\\]", program_headers)
            paths = re.findall(r"\\((?:RPATH|RUNPATH)\\).*\\[(.*?)\\]", dynamic)
            item = {
                "path": rel, "soname": soname, "needed": needed,
                "sha256": sha256_file(path),
                "elf_class": elf_class.group(1).strip() if elf_class else None,
                "machine": machine.group(1).strip() if machine else None,
                "endianness": endian.group(1).strip() if endian else None,
                "interpreter": interpreter.group(1) if interpreter else None,
                "runpath_rpath": paths,
            }
            sonames[soname].append(item)
            elf.append(item)
        except Exception as exc:
            errors.append({"path": rel, "error": str(exc)})

    for path in regular_files:
        rel = path.relative_to(root).as_posix()
        try:
            if path.name.endswith(".prop"):
                for line_no, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
                    value = line.strip()
                    if value and not value.startswith("#") and "=" in value:
                        key, prop_value = value.split("=", 1)
                        props.append({"file": rel, "line": line_no, "key": key.strip(), "value": prop_value.strip()})
            if path.name == "init.rc" or (path.name.startswith("init.") and path.name.endswith(".rc")):
                init.append(rel)
                content = path.read_text(errors="ignore")
                for match in re.finditer(r"(?m)^\\s*service\\s+(\\S+)\\s+(.*)$", content):
                    init_services.append({
                        "file": rel, "line": content[:match.start()].count("\\n") + 1,
                        "name": match.group(1), "command": match.group(2).strip(),
                    })
                for line_no, line in enumerate(content.splitlines(), 1):
                    imported = re.match(r"\\s*import\\s+(\\S+)", line)
                    if imported:
                        init_imports.append({"file": rel, "line": line_no, "target": imported.group(1)})
                    action = re.match(r"\\s*on\\s+(.+)", line)
                    if action:
                        init_actions.append({"file": rel, "line": line_no, "trigger": action.group(1)})
            if path.name.startswith("ld.config") or path.name.endswith("linker.config.json"):
                ldconfig.append({"path": rel, "sha256": sha256_file(path)})
            if path.suffix == ".apk": apks.append(rel)
            if path.suffix == ".apex": apex.append(rel)
            if "overlay" in path.parts: overlays.append(rel)
            if "fstab" in path.name.lower(): fstab.append(rel)
            if re.search(r"(?i)(\\bhal\\b|\\bvendor\\b|\\bservice\\b|\\bdaemon\\b|\\bcodec\\b|\\btelephony\\b|\\baudio\\b|\\bcamera\\b)", path.name) and (path.suffix in (".rc", ".xml", ".json", ".so") or path.name.endswith(".txt")):
                hal_hints.append(rel)
        except Exception as exc:
            errors.append({"path": rel, "error": str(exc)})

    soname_groups = {name: sorted(items, key=lambda x: x["path"]) for name, items in sonames.items() if len(items) > 1}
    property_groups = collections.defaultdict(list)
    for item in props:
        property_groups[item["key"]].append(item)
    property_conflicts = {
        key: items for key, items in property_groups.items()
        if len({item["value"] for item in items}) > 1
    }
    repeated_property_keys = {key: items for key, items in property_groups.items() if len(items) > 1}

    report = {
        "schema": "a31-system-audit-v4",
        "root": str(root),
        "file_count": len(files),
        "regular_file_count": len(regular_files),
        "elf_count": len(elf),
        "elf": elf,
        "exact_duplicate_files": exact_duplicates,
        "same_basename_different_content": basename_conflicts,
        "duplicate_sonames": soname_groups,
        "property_conflicts": property_conflicts,
        "repeated_property_keys": repeated_property_keys,
        "properties": props,
        "init_rc": init, "init_services": init_services,
        "init_imports": init_imports, "init_actions": init_actions,
        "linker_config_files": ldconfig, "fstab_candidates": fstab,
        "hal_service_name_hints": sorted(set(hal_hints)),
        "apk_count": len(apks), "apks": apks,
        "apex_count": len(apex), "apex": apex,
        "overlay_paths": overlays,
        "errors": errors + hash_errors,
        "patches_applied": [],
        "boot_compatibility": "NOT ASSESSED",
        "system_ext_layout_note": "system_ext may be merged beneath system; no separate system_ext partition/image is assumed.",
        "notes": [
            "Exact duplicate files are grouped by SHA-256 and size; this does not imply either copy is safe to delete.",
            "Same basename with different SHA-256 is a review candidate, not proof of incompatibility.",
            "Duplicate SONAMEs are findings, not proof of harmful duplication.",
            "Property and init inventory is not runtime validation.",
            "HAL filename hints are heuristic only.",
            "No files are modified.",
        ],
    }
    P(args.report).write_text(json.dumps(report, indent=2) + "\\n")
    lines = [
        "System-side Tree Audit", "======================",
        f"Files: {len(files)} | ELF: {len(elf)} | APK: {len(apks)} | APEX: {len(apex)} | init services: {len(init_services)}",
        "", f"Exact duplicate content groups: {len(exact_duplicates)}",
    ]
    for group in exact_duplicates:
        lines.append(f"- SHA256 {group['sha256']} ({group['size']} bytes): " + ", ".join(group["files"]))
    lines += ["", f"Same basename, different content groups: {len(basename_conflicts)}"]
    for group in basename_conflicts:
        lines.append(f"- {group['basename']}: " + ", ".join(f"{x['path']} [{x['sha256']}]" for x in group["files"]))
    lines += ["", "Duplicate SONAME candidates:"]
    for name, items in soname_groups.items():
        lines.append(f"- {name}: " + ", ".join(x["path"] for x in items))
    lines += ["", "Conflicting property values:"]
    for key, items in property_conflicts.items():
        lines.append(f"- {key}: " + ", ".join(f"{x['value']} ({x['file']}:{x['line']})" for x in items))
    lines += ["", "Init RC files:"] + ["- " + x for x in init]
    lines += ["", "Init services:"] + [f"- {x['name']} ({x['file']}:{x['line']}) -> {x['command']}" for x in init_services]
    lines += ["", "Linker config files:"] + ["- " + x["path"] for x in ldconfig]
    lines += ["", "Fstab candidates:"] + ["- " + x for x in fstab]
    lines += ["", "Init imports:"] + [f"- {x['file']}:{x['line']} -> {x['target']}" for x in init_imports]
    lines += ["", "Init triggers:"] + [f"- {x['file']}:{x['line']} -> {x['trigger']}" for x in init_actions]
    lines += ["", "HAL/service name hints:"] + ["- " + x for x in sorted(set(hal_hints))]
    lines += ["", "APEX inventory:"] + ["- " + x for x in apex]
    lines += ["", "APK inventory:"] + ["- " + x for x in apks]
    lines += ["", "Boot compatibility: NOT ASSESSED", "No files were modified."]
    P(args.props_report).write_text("\\n".join(lines) + "\\n")
    print(
        f"Audit complete: {args.report}; {args.props_report}; "
        f"ELF={len(elf)}, exact_duplicate_groups={len(exact_duplicates)}, "
        f"basename_conflicts={len(basename_conflicts)}, SONAME_groups={len(soname_groups)}, "
        f"property_conflicts={len(property_conflicts)}, init_services={len(init_services)}"
    )


if __name__ == "__main__":
    main()

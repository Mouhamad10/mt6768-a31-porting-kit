#!/usr/bin/env python3
"""Evidence-first Android HAL / ELF dependency / linker-namespace audit.

Read-only. Static dependency presence is not proof of Android linker loadability.
"""
import argparse
import collections
import hashlib
import json
import pathlib
import re
import subprocess
import tempfile
import zipfile
import xml.etree.ElementTree as ET

MAX_CONFIG_BYTES = 4 * 1024 * 1024
MAX_XML_BYTES = 8 * 1024 * 1024
MAX_FILES = 200000


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def readelf(path, flag):
    result = subprocess.run(
        ["readelf", flag, str(path)], text=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=30,
    )
    if result.returncode:
        raise RuntimeError("readelf " + flag + " failed: " + result.stderr.strip())
    return result.stdout


def elf_record(path, root, partition):
    rel = path.relative_to(root).as_posix()
    dynamic = readelf(path, "-d")
    header = readelf(path, "-h")
    needed = re.findall(r"\(NEEDED\).*?\[(.*?)\]", dynamic)
    soname_match = re.search(r"\(SONAME\).*?\[(.*?)\]", dynamic)
    machine = re.search(r"^\s*Machine:\s*(.+)$", header, re.M)
    elf_class = re.search(r"^\s*Class:\s*(.+)$", header, re.M)
    endian = re.search(r"^\s*Data:\s*(.+)$", header, re.M)
    return {
        "partition": partition, "path": rel,
        "soname": soname_match.group(1) if soname_match else path.name,
        "needed": needed,
        "machine": machine.group(1).strip() if machine else None,
        "elf_class": elf_class.group(1).strip() if elf_class else None,
        "endianness": endian.group(1).strip() if endian else None,
        "sha256": sha256(path),
    }


def parse_linker_configs(root, partition, errors):
    rows = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        if not (path.name.startswith("ld.config") or path.name.endswith("linker.config.json")):
            continue
        try:
            if path.stat().st_size > MAX_CONFIG_BYTES:
                errors.append({"path": path.relative_to(root).as_posix(),
                               "error": "linker config exceeds size limit"})
                continue
            content = path.read_text(errors="replace")
            props = {}
            if path.name.endswith(".json"):
                parsed = json.loads(content)
                def flatten(value, prefix=""):
                    if isinstance(value, dict):
                        for key, child in value.items():
                            name = prefix + ("." if prefix else "") + str(key)
                            flatten(child, name)
                    elif isinstance(value, list):
                        for index, child in enumerate(value):
                            flatten(child, prefix + "." + str(index))
                    elif "namespace." in prefix or prefix in ("dir.system", "dir.vendor", "dir.product", "dir.odm"):
                        props.setdefault(prefix, []).append({"value": str(value), "line": None})
                flatten(parsed)
            else:
                current_section = None
                for line_no, line in enumerate(content.splitlines(), 1):
                    value = line.strip()
                    if not value or value.startswith("#"):
                        continue
                    section = re.fullmatch(r"\[([^]]+)\]", value)
                    if section:
                        current_section = section.group(1)
                        continue
                    if "=" not in value:
                        continue
                    key, val = value.split("=", 1)
                    key, val = key.strip(), val.strip()
                    if key.startswith("namespace.") or key in ("dir.system", "dir.vendor", "dir.product", "dir.odm"):
                        props.setdefault(key, []).append({"value": val, "line": line_no,
                                                          "section": current_section})
            rows.append({"partition": partition, "path": path.relative_to(root).as_posix(),
                         "sha256": sha256(path), "namespace_properties": props})
        except OSError as exc:
            errors.append({"path": path.relative_to(root).as_posix(), "error": str(exc)})
    return rows


def parse_vintf(root, partition, errors):
    hals = []
    def local_name(tag):
        return tag.rsplit("}", 1)[-1]
    def child_text(node, wanted):
        for child in list(node):
            if local_name(child.tag) == wanted:
                value = (child.text or "").strip()
                if value:
                    return value
        return ""
    for path in sorted(root.rglob("*.xml")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix().lower()
        if not any(token in rel for token in ("vintf", "manifest", "compatibility_matrix")):
            continue
        try:
            if path.stat().st_size > MAX_XML_BYTES:
                errors.append({"path": path.relative_to(root).as_posix(),
                               "error": "VINTF XML exceeds size limit"})
                continue
            tree = ET.parse(path)
            for hal in (node for node in tree.iter() if local_name(node.tag) == "hal"):
                name = child_text(hal, "name")
                transport = child_text(hal, "transport")
                versions = [(node.text or "").strip() for node in hal.iter()
                            if local_name(node.tag) == "version" and (node.text or "").strip()]
                interfaces = []
                for interface in (node for node in hal.iter()
                                  if local_name(node.tag) == "interface"):
                    iname = child_text(interface, "name")
                    instances = [(node.text or "").strip() for node in interface.iter()
                                 if local_name(node.tag) in ("instance", "regex-instance")
                                 and (node.text or "").strip()]
                    if iname:
                        interfaces.append({"name": iname, "instances": instances})
                fqnames = [(node.text or "").strip() for node in hal.iter()
                           if local_name(node.tag) == "fqname" and (node.text or "").strip()]
                if name or interfaces or fqnames:
                    hals.append({"partition": partition, "file": path.relative_to(root).as_posix(),
                                 "document_type": "compatibility_matrix" if "compatibility_matrix" in rel else "manifest_or_fragment",
                                 "format": hal.attrib.get("format"), "name": name,
                                 "transport": transport, "versions": versions,
                                 "interfaces": interfaces, "fqnames": fqnames})
        except (OSError, ET.ParseError) as exc:
            errors.append({"path": path.relative_to(root).as_posix(), "error": "VINTF parse: " + str(exc)})
    return hals

def parse_init_services(root, partition, errors):
    services = []
    for path in sorted(root.rglob("*.rc")):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            content = path.read_text(errors="replace")
            for match in re.finditer(r"(?m)^\s*service\s+(\S+)\s+(\S+)", content):
                executable = match.group(2)
                if executable.startswith("/"):
                    services.append({"partition": partition,
                                     "file": path.relative_to(root).as_posix(),
                                     "line": content[:match.start()].count("\n") + 1,
                                     "name": match.group(1), "executable": executable})
        except OSError as exc:
            errors.append({"path": path.relative_to(root).as_posix(), "error": str(exc)})
    return services


def scan_tree(root, partition, errors):
    root = pathlib.Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError(str(root) + " is not a directory")
    files = sorted(root.rglob("*"))
    if len(files) > MAX_FILES:
        raise ValueError(str(root) + " exceeds file scan limit")
    elf = []
    for path in files:
        if not path.is_file() or path.is_symlink():
            continue
        try:
            with path.open("rb") as stream:
                if stream.read(4) != b"\x7fELF":
                    continue
            elf.append(elf_record(path, root, partition))
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            errors.append({"partition": partition, "path": path.relative_to(root).as_posix(),
                           "error": str(exc)})
    elf_by_path = {item["path"]: item for item in elf}
    for path in files:
        if not path.is_symlink():
            continue
        try:
            resolved = path.resolve(strict=True)
            if not resolved.is_file() or not resolved.is_relative_to(root):
                continue
            target_rel = resolved.relative_to(root).as_posix()
            target = elf_by_path.get(target_rel)
            if target is not None:
                target.setdefault("symlink_aliases", []).append(path.relative_to(root).as_posix())
        except (OSError, RuntimeError):
            continue
    for item in elf:
        item["symlink_aliases"] = sorted(set(item.get("symlink_aliases", [])))
    return {
        "root": str(root), "elf": elf,
        "linker_configs": parse_linker_configs(root, partition, errors),
        "vintf_hals": parse_vintf(root, partition, errors),
        "init_services": parse_init_services(root, partition, errors),
    }



def scan_apex_payloads(system_root, errors):
    """Mount each flat APEX payload read-only and index its ELF providers."""
    root = pathlib.Path(system_root).resolve(strict=True)
    rows = []
    for apex in sorted(root.rglob("*.apex")):
        if not apex.is_file() or apex.is_symlink():
            continue
        rel = apex.relative_to(root).as_posix()
        try:
            with zipfile.ZipFile(apex) as archive:
                info = next((item for item in archive.infolist()
                             if item.filename == "apex_payload.img" and not item.is_dir()), None)
                if info is None:
                    raise ValueError("flat APEX has no apex_payload.img")
                if info.file_size <= 0 or info.file_size > 4 * 1024 * 1024 * 1024:
                    raise ValueError("APEX payload size outside supported range")
                with tempfile.TemporaryDirectory(prefix="a31-apex-elf-") as temp:
                    temp_root = pathlib.Path(temp)
                    payload = temp_root / "apex_payload.img"
                    mountpoint = temp_root / "mnt"
                    mountpoint.mkdir()
                    with archive.open(info) as source, payload.open("wb") as target:
                        copied = 0
                        while True:
                            chunk = source.read(1024 * 1024)
                            if not chunk:
                                break
                            copied += len(chunk)
                            if copied > info.file_size:
                                raise ValueError("APEX payload expanded beyond ZIP member size")
                            target.write(chunk)
                    if copied != info.file_size:
                        raise ValueError("APEX payload size differs from ZIP directory")
                    mount_result = subprocess.run(
                        ["mount", "-o", "loop,ro,noload", str(payload), str(mountpoint)],
                        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                    if mount_result.returncode:
                        raise RuntimeError("read-only APEX payload mount failed: " + mount_result.stderr.strip())
                    try:
                        tree = scan_tree(mountpoint, "apex:" + apex.name, errors)
                        rows.append({"apex": rel, "payload_sha256": sha256(payload),
                                     "elf_count": len(tree["elf"]), "tree": tree})
                    finally:
                        unmount = subprocess.run(["umount", str(mountpoint)], text=True,
                                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                        if unmount.returncode:
                            errors.append({"partition": "apex:" + apex.name, "path": rel,
                                           "error": "APEX payload unmount failed: " + unmount.stderr.strip()})
        except (OSError, RuntimeError, ValueError, zipfile.BadZipFile, subprocess.TimeoutExpired) as exc:
            errors.append({"partition": "apex:" + apex.name, "path": rel, "error": str(exc)})
    return rows

def compare_abi(requester, provider):
    keys = ("machine", "elf_class", "endianness")
    return {key: {"requester": requester.get(key), "provider": provider.get(key)}
            for key in keys if requester.get(key) and provider.get(key)
            and requester.get(key) != provider.get(key)}


def build_report(system, vendor, errors, apex_trees=None, vendor_identity=None, vendor_role='unspecified'):
    apex_trees = apex_trees or []
    apex_records = [item for row in apex_trees for item in row["tree"]["elf"]]
    all_records = system["elf"] + (vendor["elf"] if vendor else []) + apex_records
    providers = collections.defaultdict(list)
    for item in all_records:
        providers[item["soname"]].append(item)
        providers[pathlib.Path(item["path"]).name].append(item)
        for alias in item.get("symlink_aliases", []):
            providers[pathlib.Path(alias).name].append(item)

    dependencies = []
    for requester in all_records:
        for needed in requester["needed"]:
            candidates = providers.get(needed, [])
            # Deduplicate providers that matched both SONAME and basename.
            unique = {(x["partition"], x["path"]): x for x in candidates}
            candidates = sorted(unique.values(), key=lambda x: (x["partition"], x["path"]))
            if not candidates:
                status = "not_assessed_without_vendor_tree" if requester["partition"] == "system" and vendor is None else "unresolved_in_scanned_trees"
                dependencies.append({"requester_partition": requester["partition"],
                                     "requester": requester["path"], "needed": needed,
                                     "status": status, "providers": []})
                continue
            provider_rows = []
            for provider in candidates:
                diffs = compare_abi(requester, provider)
                complete = all(requester.get(key) and provider.get(key)
                               for key in ("machine", "elf_class", "endianness"))
                provider_rows.append({"partition": provider["partition"], "path": provider["path"],
                                      "abi_differences": diffs,
                                      "abi_evidence_complete": complete})
            status = "abi_mismatch_candidate" if all(x["abi_differences"] for x in provider_rows) else "provider_candidate_found"
            dependencies.append({"requester_partition": requester["partition"],
                                 "requester": requester["path"], "needed": needed,
                                 "status": status, "providers": provider_rows})

    elf_by_path = {(x["partition"], x["path"].lstrip("/")): x for x in all_records}
    service_links = []
    for tree in (system, vendor):
        if not tree:
            continue
        for service in tree["init_services"]:
            item = dict(service)
            executable_rel = service["executable"].lstrip("/")
            prefixes = ("vendor/", "odm/") if service["partition"] == "vendor" else ("system/", "system_ext/", "product/")
            for prefix in prefixes:
                if executable_rel.startswith(prefix):
                    executable_rel = executable_rel[len(prefix):]
                    break
            item["elf_match"] = elf_by_path.get((service["partition"], executable_rel))
            item["binary_status"] = "ELF_inventory_match" if item["elf_match"] else "binary_not_found_in_scanned_tree"
            service_links.append(item)

    return {
        "schema": "a31-hal-elf-linker-audit-v1",
        "system_root": system["root"],
        "vendor_root": vendor["root"] if vendor else None,
        "vendor_tree_supplied": vendor is not None,
        "vendor_tree_identity": vendor_identity,
        "vendor_tree_role": vendor_role,
        "vendor_tree_is_target_match": vendor is not None and vendor_role == "target-match",
        "elf_count": len(all_records),
        "apex_payload_count": len(apex_trees),
        "apex_payload_elf_count": len(apex_records),
        "apex_payloads": [{"apex": row["apex"], "payload_sha256": row["payload_sha256"], "elf_count": row["elf_count"]} for row in apex_trees],
        "elf": all_records,
        "dependency_edges": dependencies,
        "dependency_summary": dict(collections.Counter(x["status"] for x in dependencies)),
        "linker_configs": system["linker_configs"] + (vendor["linker_configs"] if vendor else []) + [x for row in apex_trees for x in row["tree"]["linker_configs"]],
        "vintf_hals": system["vintf_hals"] + (vendor["vintf_hals"] if vendor else []) + [x for row in apex_trees for x in row["tree"]["vintf_hals"]],
        "init_services": service_links,
        "errors": errors,
        "interpretation": [
            "A provider candidate is inventory evidence only; it does not prove linker namespace visibility, symbol availability, version-script compatibility, or successful dlopen.",
            "Unresolved dependencies without a vendor tree are not classified as missing from the device.",
            "Linker namespace properties are preserved as evidence; this tool does not emulate Android linkerconfig.",
            "VINTF declarations and init service commands are inventoried, not validated against a running device or servicemanager.",
            "No files are modified and no libraries are copied, replaced, stripped, or deleted.",
        ],
        "runtime_compatibility": "NOT ASSESSED",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system_tree", help="Extracted system-side tree")
    parser.add_argument("--vendor-tree", help="Optional matching stock A31 vendor/odm tree")
    parser.add_argument("--vendor-identity", help="Human-readable vendor image identity/fingerprint")
    parser.add_argument("--vendor-role", choices=("unspecified", "target-match", "comparison-only"),
                        default="unspecified", help="Whether vendor is the exact target or only a comparison donor")
    parser.add_argument("--scan-apex-payloads", action="store_true",
                        help="mount flat APEX payload images read-only and include their ELF providers")
    parser.add_argument("--output", default="hal-elf-linker-audit.json")
    args = parser.parse_args()
    errors = []
    system = scan_tree(args.system_tree, "system", errors)
    vendor = scan_tree(args.vendor_tree, "vendor", errors) if args.vendor_tree else None
    apex_trees = scan_apex_payloads(args.system_tree, errors) if args.scan_apex_payloads else []
    report = build_report(system, vendor, errors, apex_trees, args.vendor_identity, args.vendor_role)
    pathlib.Path(args.output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": args.output, "elf_count": report["elf_count"],
                      "dependency_summary": report["dependency_summary"],
                      "apex_payload_count": report["apex_payload_count"],
                      "apex_payload_elf_count": report["apex_payload_elf_count"],
                      "vintf_hal_count": len(report["vintf_hals"]),
                      "init_service_count": len(report["init_services"]),
                      "vendor_tree_supplied": report["vendor_tree_supplied"],
                      "vendor_tree_identity": report["vendor_tree_identity"],
                      "vendor_tree_role": report["vendor_tree_role"],
                      "error_count": len(errors),
                      "runtime_compatibility": report["runtime_compatibility"]}, indent=2))


if __name__ == "__main__":
    main()

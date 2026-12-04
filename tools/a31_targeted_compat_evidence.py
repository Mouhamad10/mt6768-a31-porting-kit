#!/usr/bin/env python3
"""Collect narrow, hash-backed evidence for the known A315F/One UI compatibility candidates.

Read-only: this tool does not alter System, Vendor, policy, APEX or BPF files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_text(path: Path, limit: int = 2 * 1024 * 1024) -> str:
    try:
        if path.is_file() and path.stat().st_size <= limit:
            return path.read_text(errors="replace")
    except OSError:
        pass
    return ""


def readelf(path: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["readelf", *args, str(path)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=8, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def malformed_default_permissions_evidence(system_root: Path) -> dict[str, Any]:
    root = system_root / "system/etc/default-permissions"
    results = []
    if not root.is_dir():
        return {"directory_present": False, "files": []}
    for path in sorted(root.glob("*.xml")):
        text = safe_text(path, limit=128 * 1024)
        if not text:
            continue
        try:
            ET.fromstring(text)
            continue
        except ET.ParseError as exc:
            results.append({
                "file": str(path.relative_to(system_root)),
                "sha256": sha256(path),
                "size_bytes": path.stat().st_size,
                "parse_error": str(exc),
                "raw_text": text[:16000],
            })
    return {"directory_present": True, "malformed_file_count": len(results), "files": results}


def platform_gid_evidence(system_root: Path, vendor_root: Path) -> dict[str, Any]:
    candidates = [
        system_root / "system/etc/permissions/platform.xml",
        system_root / "system/system_ext/etc/permissions/platform.xml",
        system_root / "system/product/etc/permissions/platform.xml",
    ]
    found: dict[str, list[dict[str, Any]]] = {}
    for path in candidates:
        text = safe_text(path)
        if not text:
            continue
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            continue
        for permission in root.iter("permission"):
            permission_name = permission.attrib.get("name")
            for node in permission.findall("group"):
                gid = node.attrib.get("gid")
                if gid and gid.startswith("vendor_"):
                    found.setdefault(gid, []).append({
                        "system_file": str(path.relative_to(system_root)),
                        "permission": permission_name,
                        "group_attributes": node.attrib,
                    })

    search_roots = [
        vendor_root / "etc/group", vendor_root / "etc/passwd",
        vendor_root / "etc/permissions", vendor_root / "etc/init",
        vendor_root / "etc/selinux",
    ]
    result = {}
    for gid, declarations in sorted(found.items()):
        refs = []
        group_file_match = False
        for base in search_roots:
            files = [base] if base.is_file() else (
                list(base.rglob("*")) if base.is_dir() else []
            )
            for path in files:
                if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
                    continue
                text = safe_text(path)
                if not text:
                    continue
                for line_no, line in enumerate(text.splitlines(), 1):
                    if re.search(r"(?<![A-Za-z0-9_])" + re.escape(gid) + r"(?![A-Za-z0-9_])", line):
                        refs.append({"vendor_file": str(path.relative_to(vendor_root)), "line": line_no})
                        if path == vendor_root / "etc/group" and line.split(":", 1)[0] == gid:
                            group_file_match = True
        result[gid] = {
            "system_declarations": declarations,
            "vendor_group_file_match": group_file_match,
            "vendor_references": refs[:100],
            "status": (
                "found_in_vendor_etc_group" if group_file_match
                else "vendor_config_reference_only" if refs
                else "no_vendor_side_declaration_found"
            ),
        }
    return {
        "system_platform_xml_files": [str(p.relative_to(system_root)) for p in candidates if p.is_file()],
        "vendor_gid_results": result,
    }


def c2_default0_evidence(vendor_root: Path) -> dict[str, Any]:
    manifest_files = []
    for base in (vendor_root / "etc/vintf", vendor_root / "etc/vintf/manifest"):
        if base.exists():
            for p in base.rglob("*.xml"):
                text = safe_text(p)
                if "default0" in text or "media.c2" in p.name.lower() or "codec2" in p.name.lower():
                    manifest_files.append({
                        "file": str(p.relative_to(vendor_root)),
                        "sha256": sha256(p),
                        "declares_default0": "default0" in text,
                        "text": text[:12000],
                    })
    rc_files = []
    for base in (vendor_root / "etc/init", vendor_root / "etc"):
        if base.exists():
            for p in base.rglob("*.rc"):
                if "c2" in p.name.lower() or "codec" in p.name.lower():
                    text = safe_text(p)
                    if text:
                        rc_files.append({
                            "file": str(p.relative_to(vendor_root)),
                            "sha256": sha256(p),
                            "text": text[:12000],
                        })
    binaries = []
    binary_roots = (vendor_root / "bin", vendor_root / "bin/hw")
    for base in binary_roots:
        if base.exists():
            for p in base.iterdir():
                if p.is_file() and ("c2" in p.name.lower() or "codec" in p.name.lower()):
                    raw = p.read_bytes()
                    binaries.append({
                        "file": str(p.relative_to(vendor_root)),
                        "size_bytes": len(raw),
                        "sha256": sha256(p),
                        "elf_machine": next((line.split(":", 1)[1].strip() for line in readelf(p, "-h").splitlines() if "Machine:" in line), None),
                        "contains_default0_string": b"default0" in raw,
                        "contains_component_store_string": b"IComponentStore" in raw,
                    })
    return {
        "manifest_files": manifest_files,
        "init_rc_files": rc_files,
        "candidate_service_binaries": binaries,
        "decision": "evidence_only_no_manifest_or_service_mutation",
    }


def bpf_evidence(system_root: Path) -> dict[str, Any]:
    bpf_root = system_root / "system/etc/bpf"
    objects = []
    if bpf_root.is_dir():
        for p in sorted(bpf_root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in (".bpf", ".o"):
                continue
            header = readelf(p, "-h")
            sections = readelf(p, "-S", "--wide")
            machine = next((line.split(":", 1)[1].strip() for line in header.splitlines() if "Machine:" in line), None)
            objects.append({
                "file": str(p.relative_to(system_root)),
                "size_bytes": p.stat().st_size,
                "sha256": sha256(p),
                "elf_machine": machine,
                "has_btf_ext": ".BTF.ext" in sections,
                "has_btf": bool(re.search(r"\s\.BTF(?:\s|$)", sections)),
                "section_names": re.findall(r"\]\s+([^\s]+)", sections)[:100],
            })
    loaders = {}
    for name in ("bpfloader", "netbpfload", "bpftool"):
        p = system_root / "system/bin" / name
        loaders[name] = {
            "present": p.is_file(),
            "path": str(p.relative_to(system_root)) if p.is_file() else None,
            "sha256": sha256(p) if p.is_file() else None,
            "size_bytes": p.stat().st_size if p.is_file() else None,
        }
    rc_files = []
    init_root = system_root / "system/etc/init"
    if init_root.is_dir():
        for p in init_root.rglob("*.rc"):
            text = safe_text(p)
            if "bpf" in text.lower():
                rc_files.append({"file": str(p.relative_to(system_root)), "sha256": sha256(p), "text": text[:12000]})
    return {
        "object_count": len(objects),
        "objects": objects,
        "loaders": loaders,
        "bpf_related_init_rc": rc_files,
        "decision": "object format and loader presence only; no verifier/runtime claim",
    }


def epoll_import_evidence(system_root: Path, vendor_root: Path) -> dict[str, Any]:
    roots = [
        system_root / "system/bin", system_root / "system/lib", system_root / "system/lib64",
        system_root / "system/system_ext/bin", system_root / "system/system_ext/lib",
        system_root / "system/system_ext/lib64", system_root / "system/product/bin",
        system_root / "system/product/lib", system_root / "system/product/lib64",
        vendor_root / "bin", vendor_root / "bin/hw", vendor_root / "lib", vendor_root / "lib64",
    ]
    scanned = 0
    imports = []
    libc_exports = []
    for base in roots:
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            try:
                with p.open("rb") as stream:
                    if stream.read(4) != b"\x7fELF":
                        continue
            except OSError:
                continue
            scanned += 1
            symbols = readelf(p, "--dyn-syms", "--wide")
            if "epoll_pwait2" not in symbols:
                continue
            lines = [line.strip() for line in symbols.splitlines() if "epoll_pwait2" in line]
            for line in lines:
                tokens = line.split()
                is_undefined = "UND" in tokens
                record = {
                    "tree_path": str(p),
                    "sha256": sha256(p),
                    "symbol_line": line,
                    "undefined_import": is_undefined,
                }
                if is_undefined:
                    imports.append(record)
                elif p.name == "libc.so":
                    libc_exports.append(record)
    return {
        "native_elf_files_scanned": scanned,
        "undefined_epoll_pwait2_imports": imports[:200],
        "libc_epoll_pwait2_exports": libc_exports[:50],
        "kernel_syscall_number": 441,
        "target_kernel_baseline": "4.14.186",
        "decision": "an undefined import is a call-site candidate; no import does not rule out raw syscall use",
    }


def runtime_apex_libc_evidence(system_root: Path) -> dict[str, Any]:
    """Inspect the actual bionic libc inside com.android.runtime.apex, not only bootstrap libc."""
    apex = system_root / "system/apex/com.android.runtime.apex"
    if not apex.is_file():
        return {"status": "runtime_apex_missing"}
    try:
        with zipfile.ZipFile(apex) as zf:
            info = zf.getinfo("apex_payload.img")
            if info.file_size > 256 * 1024 * 1024:
                return {"status": "payload_exceeds_safety_limit", "payload_bytes": info.file_size}
            payload_bytes = zf.read("apex_payload.img")
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        return {"status": "payload_unreadable", "error": str(exc)}

    result = {
        "status": "payload_extracted_for_read_only_analysis",
        "apex_sha256": sha256(apex),
        "payload_size_bytes": len(payload_bytes),
        "payload_sha256": hashlib.sha256(payload_bytes).hexdigest(),
        "libc": [],
    }
    with tempfile.TemporaryDirectory(prefix="a31-runtime-apex-") as temp:
        payload = Path(temp) / "apex_payload.img"
        payload.write_bytes(payload_bytes)
        for inner in ("/lib64/bionic/libc.so", "/lib/bionic/libc.so"):
            output = Path(temp) / (Path(inner).parent.name + "-" + Path(inner).name)
            try:
                command = subprocess.run(
                    ["debugfs", "-R", f"dump {inner} {output}", str(payload)],
                    text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=20, check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                result["libc"].append({"apex_path": inner, "status": "debugfs_unavailable", "error": str(exc)})
                continue
            if command.returncode != 0 or not output.is_file():
                result["libc"].append({
                    "apex_path": inner, "status": "not_extracted",
                    "debugfs_exit": command.returncode,
                    "stderr": command.stderr[-1000:],
                })
                continue
            symbols = readelf(output, "--dyn-syms", "--wide")
            notes = readelf(output, "-n")
            lines = [line.strip() for line in symbols.splitlines() if "epoll_pwait2" in line]
            build_id = re.search(r"Build ID:\s*([0-9a-fA-F]+)", notes)
            result["libc"].append({
                "apex_path": inner,
                "status": "extracted",
                "size_bytes": output.stat().st_size,
                "sha256": sha256(output),
                "build_id": build_id.group(1) if build_id else None,
                "epoll_pwait2_symbol_lines": lines,
            })
    return result


def tethering_apex_evidence(system_root: Path) -> dict[str, Any]:
    """Extract only named network/BPF payload members from the Tethering APEX for ELF inspection."""
    apex = system_root / "system/apex/com.android.tethering.apex"
    if not apex.is_file():
        return {"status": "tethering_apex_missing"}
    try:
        with zipfile.ZipFile(apex) as zf:
            info = zf.getinfo("apex_payload.img")
            if info.file_size > 256 * 1024 * 1024:
                return {"status": "payload_exceeds_safety_limit", "payload_bytes": info.file_size}
            payload_bytes = zf.read("apex_payload.img")
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        return {"status": "payload_unreadable", "error": str(exc)}

    candidates = (
        "/bin/netbpfload", "/bin/bpfloader", "/bin/netd",
        "/lib64/libservice-connectivity.so", "/lib64/libnetd_updatable.so",
        "/lib64/libnetd_client.so", "/lib64/libnetdutils.so",
        "/lib64/libbpf.so", "/lib/libservice-connectivity.so",
        "/lib/libnetd_updatable.so",
    )
    result = {
        "status": "payload_extracted_for_read_only_analysis",
        "apex_sha256": sha256(apex),
        "payload_size_bytes": len(payload_bytes),
        "payload_sha256": hashlib.sha256(payload_bytes).hexdigest(),
        "members": [],
    }
    with tempfile.TemporaryDirectory(prefix="a31-tethering-apex-") as temp:
        payload = Path(temp) / "apex_payload.img"
        payload.write_bytes(payload_bytes)
        for index, inner in enumerate(candidates):
            output = Path(temp) / f"member-{index}"
            try:
                command = subprocess.run(
                    ["debugfs", "-R", f"dump {inner} {output}", str(payload)],
                    text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=20, check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                result["members"].append({"apex_path": inner, "status": "debugfs_unavailable", "error": str(exc)})
                continue
            if command.returncode != 0 or not output.is_file():
                continue
            dynamic = readelf(output, "-d")
            symbols = readelf(output, "--dyn-syms", "--wide")
            notes = readelf(output, "-n")
            header = readelf(output, "-h")
            build_id = re.search(r"Build ID:\s*([0-9a-fA-F]+)", notes)
            result["members"].append({
                "apex_path": inner,
                "status": "extracted",
                "size_bytes": output.stat().st_size,
                "sha256": sha256(output),
                "elf_machine": next((line.split(":", 1)[1].strip() for line in header.splitlines() if "Machine:" in line), None),
                "build_id": build_id.group(1) if build_id else None,
                "needed": re.findall(r"Shared library: \[([^]]+)\]", dynamic),
                "epoll_pwait2_symbol_lines": [line.strip() for line in symbols.splitlines() if "epoll_pwait2" in line],
            })
    return result


def compressed_apex_evidence(system_root: Path) -> dict[str, Any]:
    root = system_root / "system/apex"
    results = []
    if root.is_dir():
        for p in sorted(root.glob("*_compressed.apex")):
            item = {"file": str(p.relative_to(system_root)), "size_bytes": p.stat().st_size, "sha256": sha256(p)}
            try:
                with zipfile.ZipFile(p) as zf:
                    names = zf.namelist()
                    item["archive_entries"] = names[:100]
                    item["has_manifest_pb"] = "apex_manifest.pb" in names
                    item["has_payload_img"] = "apex_payload.img" in names
                    item["has_pubkey"] = "apex_pubkey" in names
                    item["payload_compressed_bytes"] = next((x.compress_size for x in zf.infolist() if x.filename == "apex_payload.img"), None)
                    item["payload_uncompressed_bytes"] = next((x.file_size for x in zf.infolist() if x.filename == "apex_payload.img"), None)
            except (OSError, zipfile.BadZipFile) as exc:
                item["archive_error"] = str(exc)
            results.append(item)
    return {"count": len(results), "packages": results}


def assess(system_root: Path, vendor_root: Path) -> dict[str, Any]:
    if system_root.is_symlink() or vendor_root.is_symlink() or not system_root.is_dir() or not vendor_root.is_dir():
        raise ValueError("System and Vendor roots must be real directories, not symlinks")
    return {
        "schema": "a31-targeted-compat-evidence-v1",
        "read_only": True,
        "system_root": str(system_root),
        "vendor_root": str(vendor_root),
        "platform_gids": platform_gid_evidence(system_root, vendor_root),
        "malformed_default_permissions": malformed_default_permissions_evidence(system_root),
        "c2_default0": c2_default0_evidence(vendor_root),
        "bpf": bpf_evidence(system_root),
        "epoll_pwait2": epoll_import_evidence(system_root, vendor_root),
        "runtime_apex_libc": runtime_apex_libc_evidence(system_root),
        "tethering_apex": tethering_apex_evidence(system_root),
        "compressed_apex": compressed_apex_evidence(system_root),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system-root", type=Path, required=True)
    parser.add_argument("--vendor-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = assess(args.system_root, args.vendor_root)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

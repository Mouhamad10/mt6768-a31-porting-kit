#!/usr/bin/env python3
"""Read-only Android Framework/DEX/ART artifact audit for extracted system trees."""
import argparse
import hashlib
import json
import pathlib
import re
import struct
import zipfile
import zlib

DEX_MAGIC = re.compile(rb"^dex\n(0[0-9]{2})\0$")
MAX_DEX = 10000
MAX_ARCHIVE_MEMBERS = 20000
MAX_TEXT_BYTES = 4 * 1024 * 1024
MAX_DEX_BYTES = 256 * 1024 * 1024


def rel(path, root):
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def inspect_dex(data, source):
    result = {"source": source, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if len(data) < 0x70:
        result.update(status="invalid", error="DEX shorter than 0x70-byte header")
        return result
    match = DEX_MAGIC.match(data[:8])
    if not match:
        result.update(status="invalid", error="invalid DEX magic/version")
        return result
    version = match.group(1).decode("ascii")
    file_size, header_size, endian = struct.unpack_from("<III", data, 32)
    checksum = struct.unpack_from("<I", data, 8)[0]
    signature = data[12:32].hex()
    errors = []
    expected_header_size = 0x78 if version == "041" else 0x70
    if header_size != expected_header_size:
        errors.append(f"unexpected header_size for DEX {version}: expected {expected_header_size}, got {header_size}")
    if endian not in (0x12345678, 0x78563412):
        errors.append("unsupported endian tag")
    dex_start, dex_end = 0, len(data)
    container_size, header_offset = len(data), 0
    if version == "041" and len(data) >= 0x78:
        container_size, header_offset = struct.unpack_from("<II", data, 0x70)
        dex_start, dex_end = header_offset, header_offset + file_size
        if container_size != len(data):
            errors.append("DEX 041 container_size does not match payload length")
        if dex_end > container_size or dex_end < dex_start:
            errors.append("DEX 041 header_offset/file_size exceeds container_size")
        if header_offset + expected_header_size > container_size:
            errors.append("DEX 041 header extends beyond container_size")
    elif file_size != len(data):
        errors.append("header file_size does not match payload length")
    if dex_end <= len(data) and dex_start + 0x70 <= dex_end:
        actual_checksum = zlib.adler32(data[dex_start + 12:dex_end]) & 0xffffffff
        actual_signature = hashlib.sha1(data[dex_start + 32:dex_end]).hexdigest()
        if checksum != actual_checksum:
            errors.append("Adler-32 checksum mismatch")
        if signature != actual_signature:
            errors.append("SHA-1 signature mismatch")
    else:
        errors.append("DEX file segment is outside container bounds")
    result.update(version=version, header_size=header_size, expected_header_size=expected_header_size, file_size=file_size, container_size=container_size, header_offset=header_offset,
                  endian_tag=hex(endian), checksum_ok=checksum == actual_checksum,
                  signature_ok=signature == actual_signature,
                  status="invalid" if errors else "valid", errors=errors)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tree", type=pathlib.Path)
    ap.add_argument("--output", type=pathlib.Path, default=pathlib.Path("framework-dex-audit.json"))
    args = ap.parse_args()
    root = args.tree.resolve(strict=True)
    if not root.is_dir():
        ap.error("tree must be a directory")

    report = {"schema": "a31-framework-dex-audit-v1", "root": str(root),
              "scope": "read-only extracted system tree; no binary or framework edits",
              "framework_jars": [], "dex_files": [], "art_runtime_artifacts": [],
              "bootclasspath_references": [], "archive_errors": [], "limits": {},
              "summary": {}}
    dex_count = 0
    archive_count = 0
    boot_refs = set()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        name = path.name.lower()
        suffix = path.suffix.lower()
        if suffix in (".odex", ".vdex", ".oat", ".art"):
            try:
                with path.open("rb") as stream:
                    magic = stream.read(8)
                report["art_runtime_artifacts"].append({
                    "path": rel(path, root), "suffix": suffix, "bytes": path.stat().st_size,
                    "magic": magic.hex(), "magic_ascii": magic.decode("ascii", "replace").rstrip("\0"),
                    "classification": "ART/OAT candidate; version compatibility not inferred"})
            except OSError as exc:
                report["archive_errors"].append({"path": rel(path, root), "error": str(exc)})
        if suffix == ".jar":
            report["framework_jars"].append({"path": rel(path, root), "bytes": path.stat().st_size})
        if suffix in (".jar", ".apk", ".zip"):
            try:
                with zipfile.ZipFile(path) as archive:
                    infos = archive.infolist()
                    archive_count += 1
                    if len(infos) > MAX_ARCHIVE_MEMBERS:
                        report["archive_errors"].append({"path": rel(path, root),
                            "error": "archive member limit exceeded", "members": len(infos)})
                        continue
                    bad = archive.testzip()
                    if bad:
                        report["archive_errors"].append({"path": rel(path, root),
                            "error": "CRC failure", "member": bad})
                    for info in infos:
                        if info.is_dir():
                            continue
                        member = info.filename
                        if member.endswith(".dex"):
                            if dex_count >= MAX_DEX:
                                continue
                            try:
                                data = archive.read(info)
                                item = inspect_dex(data, rel(path, root) + "!" + member)
                                report["dex_files"].append(item)
                                dex_count += 1
                            except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
                                report["archive_errors"].append({"path": rel(path, root),
                                    "member": member, "error": str(exc)})
            except (OSError, zipfile.BadZipFile) as exc:
                report["archive_errors"].append({"path": rel(path, root), "error": str(exc)})
        elif suffix == ".dex":
            if dex_count < MAX_DEX:
                try:
                    report["dex_files"].append(inspect_dex(path.read_bytes(), rel(path, root)))
                    dex_count += 1
                except OSError as exc:
                    report["archive_errors"].append({"path": rel(path, root), "error": str(exc)})
        if suffix in (".prop", ".rc", ".xml", ".txt", ".config", ".prof"):
            try:
                if path.stat().st_size > MAX_TEXT_BYTES:
                    continue
                text = path.read_text(errors="replace")
                for token in re.findall(r"(?:/system/framework/|/system_ext/framework/)[A-Za-z0-9_./+-]+?\.jar\b", text):
                    boot_refs.add(token)
            except OSError:
                pass

    report["bootclasspath_references"] = sorted(boot_refs)
    invalid = [x for x in report["dex_files"] if x["status"] == "invalid"]
    report["limits"] = {"max_dex_entries": MAX_DEX, "max_archive_members": MAX_ARCHIVE_MEMBERS,
                        "max_text_file_bytes": MAX_TEXT_BYTES, "max_dex_bytes": MAX_DEX_BYTES, "dex_limit_reached": dex_count >= MAX_DEX}
    report["summary"] = {"framework_jar_count": len(report["framework_jars"]),
                         "dex_entry_count": dex_count, "invalid_dex_count": len(invalid),
                         "art_runtime_artifact_count": len(report["art_runtime_artifacts"]),
                         "bootclasspath_reference_count": len(boot_refs),
                         "archive_error_count": len(report["archive_errors"]),
                         "validation": "needs-review" if invalid or report["archive_errors"] else "static-audit"}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 1 if invalid or report["archive_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Inventory image-like members of ZIP/TAR/7z archives without extracting them."""
import argparse
import json
import os
import tempfile
import pathlib
import shutil
import subprocess
import tarfile
import zipfile

try:
    from .gsi_prepare import IMAGE_NAMES
except ImportError:
    from gsi_prepare import IMAGE_NAMES

SUFFIXES = (".img", ".img.xz", ".img.gz", ".img.lz4", ".img.zst", ".bin", ".raw", ".ext4", ".erofs")


def _candidate(name):
    lower = name.lower()
    return lower.endswith(SUFFIXES)


def _seven_zip_inventory(path):
    tool = shutil.which("7z") or shutil.which("7zz")
    if not tool:
        raise ValueError("7z/7zz is required to inventory this archive")
    result = subprocess.run([tool, "l", "-slt", str(path)], capture_output=True, text=True)
    if result.returncode:
        raise ValueError("7z listing failed: " + result.stderr[-3000:])
    items = []
    for block in result.stdout.split("----------"):
        record = {}
        for line in block.splitlines():
            if " = " in line:
                key, value = line.split(" = ", 1)
                record[key] = value
        name = record.get("Path")
        if not name or record.get("Folder") == "+" or record.get("Attributes", "").startswith("D"):
            continue
        if _candidate(name):
            try:
                size = int(record.get("Size", "0"))
            except ValueError:
                size = 0
            items.append({"name": name, "size": size, "kind": "7z"})
    return items


def inventory(p):
    p = pathlib.Path(p)
    with p.open("rb") as stream:
        magic = stream.read(6)
    items = []
    if zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as archive:
            items = [
                {"name": info.filename, "size": info.file_size,
                 "compressed_size": info.compress_size, "kind": "zip"}
                for info in archive.infolist()
                if not info.is_dir() and _candidate(info.filename)
            ]
    elif tarfile.is_tarfile(p):
        with tarfile.open(p, "r:*") as archive:
            items = [
                {"name": info.name, "size": info.size, "kind": "tar"}
                for info in archive.getmembers()
                if info.isfile() and _candidate(info.name)
            ]
    elif magic == bytes.fromhex("377abcaf271c"):
        items = _seven_zip_inventory(p)
    else:
        raise ValueError("supported inventory containers: ZIP, TAR and 7z")
    system_candidates = [
        item for item in items
        if pathlib.PurePosixPath(item["name"]).name.lower() in IMAGE_NAMES
    ]
    return {
        "archive": str(p),
        "image_candidates": items,
        "system_candidates": system_candidates,
        "selection_required": len(system_candidates) > 1,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive")
    parser.add_argument("--json")
    args = parser.parse_args()
    report = inventory(args.archive)
    output = json.dumps(report, indent=2)
    print(output)
    if args.json:
        target_arg = pathlib.Path(args.json)
        if target_arg.is_symlink():
            raise SystemExit("report output must not be a symlink")
        target = target_arg.resolve()
        if target == pathlib.Path(args.archive).resolve():
            raise SystemExit("report output must not overwrite the input archive")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                             prefix=".archive-inventory-", delete=False) as stream:
                temporary = pathlib.Path(stream.name)
                stream.write(output + "\n")
            os.replace(temporary, target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
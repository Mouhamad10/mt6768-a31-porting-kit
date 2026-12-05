#!/usr/bin/env python3
"""Inspect and selectively extract Android OTA payload.bin system partitions."""
import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

MAX_BYTES = 8 * 1024**3


def sha256(path):
    digest = hashlib.sha256()
    with pathlib.Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_payload_source(path):
    path = pathlib.Path(path)
    with path.open("rb") as stream:
        if stream.read(4) == b"CrAU":
            return True
    if not zipfile.is_zipfile(path):
        return False
    with zipfile.ZipFile(path) as archive:
        names = [p.filename.lower().split("/")[-1] for p in archive.infolist() if not p.is_dir()]
    # Prefer a directly packaged system image if the same ZIP contains both.
    system_names = {"system.img", "system.raw", "system", "system.ext4", "system.erofs",
                    "system.img.xz", "system.img.gz", "system.img.lz4"}
    if any(name in system_names for name in names):
        return False
    return "payload.bin" in names


def parse_partition_list(output):
    parts = {}
    for line in output.splitlines():
        match = re.fullmatch(r"([A-Za-z0-9_]+):([0-9]+)", line.strip())
        if match:
            parts[match.group(1)] = int(match.group(2)) * 1024
    if not parts:
        raise ValueError("payload-dumper-go returned no machine-readable partitions")
    return parts


def choose_system_partitions(parts, slot="auto"):
    names = set(parts)
    if "system" in names:
        system = "system"
        suffix = ""
    else:
        available = [name for name in ("system_a", "system_b") if name in names]
        if slot in ("a", "b"):
            system = "system_" + slot
            if system not in names:
                raise ValueError("requested slot partition is absent: " + system)
        elif len(available) == 1:
            system = available[0]
        elif len(available) > 1:
            raise ValueError("payload contains both system_a and system_b; choose --slot a or --slot b")
        else:
            raise ValueError("payload contains no system/system_a/system_b partition")
        suffix = system[-2:]
    selected = [system]
    ext_candidates = ["system_ext" + suffix, "system_ext"]
    system_ext = next((name for name in ext_candidates if name in names), None)
    if system_ext and system_ext not in selected:
        selected.append(system_ext)
    return selected


def extract(source, output_dir, binary="payload-dumper-go", slot="auto", max_bytes=MAX_BYTES):
    source = pathlib.Path(source).resolve()
    output_dir = pathlib.Path(output_dir).resolve()
    if not source.is_file():
        raise ValueError("payload source is not a file")
    if not is_payload_source(source):
        raise ValueError("input is not a raw payload.bin or OTA ZIP containing payload.bin")
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    if output_dir == source or source in output_dir.parents or output_dir in source.parents:
        raise ValueError("input and output paths must not overlap")
    if not shutil.which(binary) and not pathlib.Path(binary).is_file():
        raise RuntimeError("payload-dumper-go is unavailable")
    output_dir.mkdir(parents=True, exist_ok=True)
    if any(output_dir.iterdir()):
        raise ValueError("payload output directory must be empty")

    listing = subprocess.run(
        [binary, "-l", "-m", "-q", str(source)],
        capture_output=True, text=True, timeout=300
    )
    if listing.returncode:
        raise RuntimeError("payload partition listing failed: " + listing.stderr[-4000:])
    parts = parse_partition_list(listing.stdout)
    selected = choose_system_partitions(parts, slot)
    declared_total = sum(parts[name] for name in selected)
    if declared_total > max_bytes:
        raise ValueError("selected payload partitions exceed extraction size limit")

    command = [binary, "-q", "-p", ",".join(selected), "-o", str(output_dir), str(source)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
    if result.returncode:
        raise RuntimeError("payload extraction failed: " + result.stderr[-6000:])

    system_partition = selected[0]
    system_file = output_dir / (system_partition + ".img")
    if not system_file.is_file():
        raise RuntimeError("payload dumper did not create " + system_file.name)
    system_size = system_file.stat().st_size
    if system_size <= 0 or system_size > max_bytes:
        raise ValueError("extracted system image has invalid size")
    if system_partition != "system":
        canonical = output_dir / "system.img"
        system_file.replace(canonical)
        system_file = canonical

    system_ext_file = None
    if len(selected) > 1:
        ext_file = output_dir / (selected[1] + ".img")
        if not ext_file.is_file() or ext_file.stat().st_size <= 0:
            raise RuntimeError("payload dumper did not create selected system_ext image")
        if ext_file.stat().st_size > max_bytes:
            raise ValueError("extracted system_ext image exceeds size limit")
        if selected[1] != "system_ext":
            canonical_ext = output_dir / "system_ext.img"
            ext_file.replace(canonical_ext)
            ext_file = canonical_ext
        system_ext_file = ext_file

    actual_total = system_file.stat().st_size + (system_ext_file.stat().st_size if system_ext_file else 0)
    if actual_total > max_bytes:
        raise ValueError("actual extracted partition images exceed size limit")

    report = {
        "schema": "a31-payload-extraction-v1",
        "source": str(source),
        "source_sha256": sha256(source),
        "payload_partitions": [{"name": name, "declared_bytes": size} for name, size in sorted(parts.items())],
        "selected_partitions": selected,
        "slot_selection": slot,
        "system_image": {"path": str(system_file), "size_bytes": system_file.stat().st_size, "sha256": sha256(system_file)},
        "system_ext_image": None if system_ext_file is None else {
            "path": str(system_ext_file), "size_bytes": system_ext_file.stat().st_size, "sha256": sha256(system_ext_file)
        },
        "system_ext_merge_required": system_ext_file is not None,
        "system_ext_merge_status": "not_implemented_requires_review" if system_ext_file is not None else "not_present",
        "delta_payload": "not_assumed_full; extraction error is authoritative if base images are required",
        "compatibility": "not_assessed",
        "boot_test": "not_performed",
        "size_limit_bytes": max_bytes,
        "actual_selected_bytes": actual_total,
    }
    (output_dir / "payload-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    detect = sub.add_parser("detect")
    detect.add_argument("input")
    run = sub.add_parser("extract")
    run.add_argument("input")
    run.add_argument("output_dir")
    run.add_argument("--binary", default="payload-dumper-go")
    run.add_argument("--slot", choices=["auto", "a", "b"], default="auto")
    run.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    args = parser.parse_args()
    try:
        if args.command == "detect":
            if is_payload_source(args.input):
                print("payload")
                return 0
            print("not-payload")
            return 1
        print(json.dumps(extract(args.input, args.output_dir, args.binary, args.slot, args.max_bytes), indent=2))
        return 0
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Safely inspect and extract Android dynamic partitions from a super.img.

Requires matching AOSP host tools: lpdump and lpunpack. Sparse super images
also require simg2img. This adapter only extracts; it never repacks or flashes.
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

DEFAULT_MAX_BYTES = 16 * 1024**3
SPARSE_MAGIC = bytes.fromhex("3aff26ed")
LP_GEOMETRY_MAGIC = bytes.fromhex("67446c61")
SAFE_PARTITION = re.compile(r"^[A-Za-z0-9_]+$")


def sha256(path):
    digest = hashlib.sha256()
    with pathlib.Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sparse_expanded_size(path, limit):
    with pathlib.Path(path).open("rb") as stream:
        header = stream.read(28)
    if len(header) < 28 or header[:4] != SPARSE_MAGIC:
        return None
    major = int.from_bytes(header[4:6], "little")
    file_header_size = int.from_bytes(header[8:10], "little")
    chunk_header_size = int.from_bytes(header[10:12], "little")
    block_size = int.from_bytes(header[12:16], "little")
    total_blocks = int.from_bytes(header[16:20], "little")
    total_chunks = int.from_bytes(header[20:24], "little")
    if major != 1 or file_header_size < 28 or chunk_header_size < 12:
        raise ValueError("unsupported or malformed Android sparse header")
    if block_size < 512 or block_size % 4 or not total_blocks or not total_chunks:
        raise ValueError("invalid Android sparse geometry")
    expanded = block_size * total_blocks
    if expanded > limit:
        raise ValueError("expanded super image exceeds configured byte limit")
    return expanded



def _sparse_has_lp_geometry(path):
    """Check sparse RAW chunks covering LP geometry offsets without unsparsing."""
    with pathlib.Path(path).open("rb") as stream:
        header = stream.read(28)
        if len(header) != 28 or header[:4] != SPARSE_MAGIC:
            return False
        major = int.from_bytes(header[4:6], "little")
        file_header_size = int.from_bytes(header[8:10], "little")
        chunk_header_size = int.from_bytes(header[10:12], "little")
        block_size = int.from_bytes(header[12:16], "little")
        total_blocks = int.from_bytes(header[16:20], "little")
        total_chunks = int.from_bytes(header[20:24], "little")
        if (major != 1 or file_header_size < 28 or file_header_size > 4096
                or chunk_header_size < 12 or chunk_header_size > 256
                or block_size < 512 or block_size % 4
                or total_blocks <= 0 or total_chunks <= 0 or total_chunks > 1_000_000):
            return False
        stream.seek(file_header_size)
        logical_offset = 0
        found = False
        for _ in range(total_chunks):
            chunk_header = stream.read(chunk_header_size)
            if len(chunk_header) != chunk_header_size:
                return False
            chunk_type = int.from_bytes(chunk_header[0:2], "little")
            chunk_blocks = int.from_bytes(chunk_header[4:8], "little")
            total_size = int.from_bytes(chunk_header[8:12], "little")
            if chunk_type == 0xCAC1:  # RAW
                payload_size = chunk_blocks * block_size
            elif chunk_type == 0xCAC2:  # FILL
                payload_size = 4
            elif chunk_type == 0xCAC3:  # DONT_CARE
                payload_size = 0
            elif chunk_type == 0xCAC4:  # CRC32
                payload_size = 4
            else:
                return False
            if total_size != chunk_header_size + payload_size:
                return False
            data_offset = stream.tell()
            if data_offset + payload_size > path.stat().st_size:
                return False
            logical_size = chunk_blocks * block_size
            if chunk_type == 0xCAC1:
                for target in (4096, 8192):
                    if logical_offset <= target and target + 4 <= logical_offset + logical_size:
                        stream.seek(data_offset + target - logical_offset)
                        if stream.read(4) == LP_GEOMETRY_MAGIC:
                            found = True
                stream.seek(data_offset + payload_size)
            else:
                stream.seek(data_offset + payload_size)
            if chunk_type != 0xCAC4:
                logical_offset += logical_size
        return found and logical_offset == total_blocks * block_size


def detect_super_image(path):
    """Return True only when raw/sparse LP geometry magic is present."""
    image = pathlib.Path(path)
    if not image.is_file():
        return False
    with image.open("rb") as stream:
        if stream.read(4) == SPARSE_MAGIC:
            try:
                sparse_expanded_size(image, DEFAULT_MAX_BYTES)
            except ValueError:
                return False
            return _sparse_has_lp_geometry(image)
        for offset in (4096, 8192):
            stream.seek(offset)
            if stream.read(4) == LP_GEOMETRY_MAGIC:
                return True
    return False


def _tool(value, name):
    candidate = value or shutil.which(name)
    if not candidate:
        raise RuntimeError(f"{name} is required; install the matching AOSP dynamic-partition host tools")
    path = pathlib.Path(candidate)
    if not path.is_file() or not os.access(path, os.X_OK):
        raise RuntimeError(f"{name} is not an executable file: {candidate}")
    return str(path.resolve())


def _run(command, timeout, label, *, capture_stdout=True):
    try:
        result = subprocess.run(
            command, text=True,
            stdout=subprocess.PIPE if capture_stdout else subprocess.DEVNULL,
            stderr=subprocess.PIPE, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{label} timed out after {timeout} seconds") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or "")[-4000:]
        raise RuntimeError(f"{label} failed (exit {result.returncode}): {detail}")
    return result


def _metadata(lpdump, image, slot, timeout):
    result = _run(
        [lpdump, f"--slot={slot}", "--json", str(image)],
        timeout, "lpdump metadata inspection",
    )
    if len(result.stdout.encode("utf-8")) > 4 * 1024 * 1024:
        raise RuntimeError("lpdump metadata JSON exceeds the 4 MiB safety limit")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("lpdump did not return valid JSON metadata") from exc
    if not isinstance(data, dict):
        raise RuntimeError("lpdump JSON root must be an object")
    block_devices = data.get("block_devices", data.get("blockDevices"))
    if not isinstance(block_devices, list) or not block_devices:
        raise RuntimeError("LP metadata does not describe its backing block devices")
    if len(block_devices) != 1:
        raise RuntimeError(
            "multi-device super layouts are not supported by this adapter; "
            "supply a single-device super image or use a multi-image LP workflow"
        )
    backing = block_devices[0]
    if not isinstance(backing, dict):
        raise RuntimeError("LP metadata contains a malformed backing block-device entry")
    backing_name = backing.get("name")
    if (not isinstance(backing_name, str) or len(backing_name.encode("utf-8")) > 36
            or not SAFE_PARTITION.fullmatch(backing_name)):
        raise RuntimeError(f"LP metadata contains an unsafe backing block-device name: {backing_name!r}")
    backing_size = backing.get("size")
    if isinstance(backing_size, bool):
        raise RuntimeError("LP metadata contains an invalid backing block-device size")
    try:
        backing_size = int(backing_size)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("LP metadata contains an invalid backing block-device size") from exc
    if backing_size <= 0 or backing_size % 512:
        raise RuntimeError("LP backing block-device size is not positive and sector-aligned")
    image_size = pathlib.Path(image).stat().st_size
    if backing_size > image_size:
        raise RuntimeError(
            f"LP backing block-device size ({backing_size}) exceeds raw super image size ({image_size})"
        )
    block_size = backing.get("block_size", backing.get("blockSize"))
    if block_size is not None:
        try:
            block_size = int(block_size)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("LP metadata contains an invalid logical block size") from exc
        if block_size <= 0 or block_size % 512:
            raise RuntimeError("LP metadata contains an invalid logical block size")
    backing_device = {
        "name": backing_name,
        "size_bytes": backing_size,
        "image_size_bytes": image_size,
        "block_size_bytes": block_size,
        "alignment_bytes": backing.get("alignment"),
        "alignment_offset_bytes": backing.get("alignment_offset", backing.get("alignmentOffset")),
    }
    entries = data.get("partitions")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("LP metadata contains no dynamic partitions")
    partitions = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise RuntimeError("LP metadata contains a malformed partition entry")
        name = entry.get("name")
        size = entry.get("size")
        if (not isinstance(name, str) or len(name.encode("utf-8")) > 36
                or not SAFE_PARTITION.fullmatch(name)):
            raise RuntimeError(f"LP metadata contains an unsafe partition name: {name!r}")
        # AOSP's proto explicitly sets json_name to snake_case for these fields;
        # accept camelCase only as a compatibility fallback for wrappers.
        is_dynamic = entry.get("is_dynamic", entry.get("isDynamic"))
        if is_dynamic is not True:
            raise RuntimeError(f"LP metadata entry is not marked dynamic: {name}")
        group_name = entry.get("group_name", entry.get("groupName"))
        if not isinstance(group_name, str) or not SAFE_PARTITION.fullmatch(group_name):
            raise RuntimeError(f"LP metadata has an invalid group name for {name}: {group_name!r}")
        if isinstance(size, bool):
            raise RuntimeError(f"LP metadata has an invalid size for {name}")
        try:
            size = int(size)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"LP metadata has an invalid size for {name}") from exc
        if size <= 0 or size % 512:
            raise RuntimeError(f"LP metadata has an invalid/non-sector-aligned size for {name}")
        if name in partitions:
            raise RuntimeError(f"LP metadata contains duplicate partition name: {name}")
        partitions[name] = {
            "name": name, "size_bytes": size,
            "group_name": group_name,
            "is_dynamic": is_dynamic,
        }
    return data, partitions, backing_device


def capacity_summary(metadata, available, backing_device):
    """Describe LP allocation without claiming that unallocated bytes are safe to resize."""
    allocated_total = sum(item["size_bytes"] for item in available.values())
    by_group = {}
    for item in available.values():
        by_group[item["group_name"]] = by_group.get(item["group_name"], 0) + item["size_bytes"]

    raw_groups = metadata.get("groups", metadata.get("partition_groups", []))
    if raw_groups is None:
        raw_groups = []
    if not isinstance(raw_groups, list):
        raise RuntimeError("LP metadata groups field is malformed")

    groups = []
    for entry in raw_groups:
        if not isinstance(entry, dict):
            raise RuntimeError("LP metadata contains a malformed group entry")
        name = entry.get("name")
        if not isinstance(name, str) or not SAFE_PARTITION.fullmatch(name):
            raise RuntimeError(f"LP metadata contains an unsafe group name: {name!r}")
        maximum = entry.get("maximum_size", entry.get("maximumSize"))
        if isinstance(maximum, bool):
            raise RuntimeError(f"LP metadata contains an invalid maximum size for group {name}")
        if maximum is not None:
            try:
                maximum = int(maximum)
            except (TypeError, ValueError) as exc:
                raise RuntimeError(f"LP metadata contains an invalid maximum size for group {name}") from exc
            if maximum < 0:
                raise RuntimeError(f"LP metadata contains a negative maximum size for group {name}")
        allocated = by_group.get(name, 0)
        groups.append({
            "name": name,
            "maximum_size_bytes": maximum,
            "allocated_partition_bytes": allocated,
            "remaining_within_group_bytes": (
                max(0, maximum - allocated) if maximum not in (None, 0) else None
            ),
            "maximum_size_unlimited_or_unspecified": maximum in (None, 0),
        })

    backing_size = backing_device["size_bytes"]
    return {
        "total_allocated_partition_bytes": allocated_total,
        "unallocated_backing_bytes_upper_bound": max(0, backing_size - allocated_total),
        "partition_bytes_by_group": dict(sorted(by_group.items())),
        "groups": groups,
        "resize_permission_established": False,
        "note": (
            "Unallocated backing bytes are only an upper bound. They include LP metadata, "
            "alignment and reserved space; logical partition resizing is not authorized "
            "without group maximum-size and on-device metadata verification."
        ),
    }


def extract_super(super_image, destination, slot=0, partitions=None,
                  max_bytes=DEFAULT_MAX_BYTES, timeout=900,
                  lpdump_path=None, lpunpack_path=None, simg2img_path=None):
    source_arg = pathlib.Path(super_image)
    dest_arg = pathlib.Path(destination)
    if source_arg.is_symlink() or dest_arg.is_symlink():
        raise ValueError("input and destination must not be symlinks")
    source = source_arg.resolve()
    dest = dest_arg.resolve()
    if not source.is_file():
        raise ValueError("super image must be a regular file")
    if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 0xFFFFFFFF:
        raise ValueError("LP metadata slot must be an unsigned 32-bit integer")
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    if source.stat().st_size > max_bytes:
        raise ValueError("super image input exceeds configured byte limit")
    sparse_size = sparse_expanded_size(source, max_bytes)
    if sparse_size is None and source.stat().st_size < 4096:
        raise ValueError("raw super image must be at least 4096 bytes")
    if source == dest or source in dest.parents or dest in source.parents:
        raise ValueError("input and destination paths must not overlap")
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise ValueError("destination must be absent or an empty directory")

    lpdump = _tool(lpdump_path, "lpdump")
    lpunpack = _tool(lpunpack_path, "lpunpack")
    simg2img = _tool(simg2img_path, "simg2img") if sparse_size is not None else None

    source_stat = source.stat()
    source_sha_before = sha256(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Sparse expansion happens before LP metadata can be read, so enforce its
    # peak temporary-space requirement before invoking simg2img.
    if sparse_size is not None:
        free_before_unsparse = shutil.disk_usage(dest.parent).free
        if free_before_unsparse < sparse_size:
            raise RuntimeError(
                f"insufficient free space to unsparse super image: need {sparse_size} bytes, have {free_before_unsparse}"
            )
    stage = pathlib.Path(tempfile.mkdtemp(prefix=".super-extract-", dir=str(dest.parent)))
    raw_dir = stage / "raw"
    images_dir = stage / "images"
    raw_dir.mkdir(mode=0o700)
    images_dir.mkdir(mode=0o700)
    raw_image = source
    try:
        if sparse_size is not None:
            raw_image = raw_dir / "super.raw.img"
            _run([simg2img, str(source), str(raw_image)], timeout, "simg2img", capture_stdout=False)
            if not raw_image.is_file() or raw_image.stat().st_size != sparse_size:
                raise RuntimeError("simg2img output size does not match sparse header geometry")

        metadata, available, backing_device = _metadata(lpdump, raw_image, slot, timeout)
        requested = list(dict.fromkeys(partitions or []))
        if requested:
            selected_names = []
            for name in requested:
                if not isinstance(name, str) or not SAFE_PARTITION.fullmatch(name) or len(name) > 36:
                    raise ValueError(f"invalid partition selector: {name!r}")
                if name not in available:
                    raise ValueError(
                        f"requested partition {name!r} is absent from selected metadata slot {slot}; "
                        "use the exact name reported by lpdump"
                    )
                if name in selected_names:
                    raise ValueError(f"partition requested more than once: {name}")
                selected_names.append(name)
            selected = [available[name] for name in selected_names]
        else:
            selected = list(available.values())
        total = sum(item["size_bytes"] for item in selected)
        if total > max_bytes:
            raise ValueError("selected logical partitions exceed configured output byte limit")
        required_space = total + (raw_image.stat().st_size if sparse_size is not None else 0)
        free_space = shutil.disk_usage(dest.parent).free
        if free_space < required_space:
            raise RuntimeError(
                f"insufficient free space: need at least {required_space} bytes, have {free_space}"
            )

        command = [lpunpack, f"--slot={slot}"]
        for item in selected:
            command.append(f"--partition={item['name']}")
        command.extend([str(raw_image), str(images_dir)])
        _run(command, timeout, "lpunpack extraction", capture_stdout=False)

        expected_outputs = {item["name"] + ".img" for item in selected}
        actual_outputs = {entry.name for entry in images_dir.iterdir()}
        if actual_outputs != expected_outputs:
            raise RuntimeError(
                f"lpunpack output set mismatch; expected {sorted(expected_outputs)}, got {sorted(actual_outputs)}"
            )
        if sparse_size is not None:
            raw_image.unlink()

        outputs = []
        for item in selected:
            name = item["name"]
            output = images_dir / f"{name}.img"
            if output.is_symlink() or not output.is_file():
                raise RuntimeError(f"lpunpack did not produce a regular image for {name}")
            actual_size = output.stat().st_size
            if actual_size != item["size_bytes"]:
                raise RuntimeError(
                    f"extracted {name}.img size mismatch: expected {item['size_bytes']}, got {actual_size}"
                )
            outputs.append({
                "name": name, "path": f"{name}.img",
                "declared_size_bytes": item["size_bytes"],
                "actual_size_bytes": actual_size, "sha256": sha256(output),
                "group_name": item["group_name"],
            })

        source_stat_after = source.stat()
        if (source_stat_after.st_size, source_stat_after.st_mtime_ns, source_stat_after.st_ino) != (
            source_stat.st_size, source_stat.st_mtime_ns, source_stat.st_ino
        ) or sha256(source) != source_sha_before:
            raise RuntimeError("super image changed during extraction; refusing to publish outputs")

        report = {
            "schema": "a31-super-extraction-v1",
            "status": "PASS",
            "input": {
                "name": source.name, "size_bytes": source.stat().st_size,
                "sha256": source_sha_before,
                "format": "android_sparse" if sparse_size is not None else "raw",
            },
            "metadata_slot": slot,
            "backing_block_device": backing_device,
            "metadata_partition_count": len(available),
            "selected_partition_count": len(selected),
            "selected_total_bytes": total,
            "available_partitions": list(available.values()),
            "capacity_analysis": capacity_summary(metadata, available, backing_device),
            "extracted_partitions": outputs,
            "tools": {
                "lpdump": lpdump, "lpunpack": lpunpack,
                "simg2img": simg2img,
            },
            "limitations": [
                "Extraction only; no system_ext merge, filesystem modification, repack or flash.",
                "Partition metadata slot is explicit/defaulted to slot 0; it is not inferred as the device's active slot.",
                "Successful host extraction does not establish target-device compatibility or bootability.",
                "Unallocated backing bytes are an upper bound, not proof that logical partitions may be resized.",
            ],
        }
        (images_dir / "super-extraction-report.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        if dest.exists():
            if dest.is_symlink() or any(dest.iterdir()):
                raise RuntimeError("destination changed during extraction; refusing to publish")
            dest.rmdir()
        os.replace(images_dir, dest)
        shutil.rmtree(stage, ignore_errors=True)
        return report
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("super_image")
    parser.add_argument("destination", nargs="?")
    parser.add_argument("--detect", action="store_true", help="identify raw or Android-sparse dynamic super images without extracting")
    parser.add_argument("--slot", type=int, default=0)
    parser.add_argument("--partition", action="append", dest="partitions",
                        help="extract only this logical partition (repeatable; default: all)")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--lpdump")
    parser.add_argument("--lpunpack")
    parser.add_argument("--simg2img")
    args = parser.parse_args()
    if args.detect:
        if detect_super_image(args.super_image):
            print("android_dynamic_super")
            return 0
        print("not_super")
        return 1
    if not args.destination:
        parser.error("destination is required unless --detect is used")
    try:
        report = extract_super(
            args.super_image, args.destination, slot=args.slot,
            partitions=args.partitions, max_bytes=args.max_bytes,
            timeout=args.timeout, lpdump_path=args.lpdump,
            lpunpack_path=args.lpunpack, simg2img_path=args.simg2img,
        )
    except Exception as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

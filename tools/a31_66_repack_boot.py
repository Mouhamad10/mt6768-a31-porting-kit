#!/usr/bin/env python3
"""Build an unsigned A31 Android boot-v2 test image from a stock boot image.

The stock ramdisk and header contract are preserved.  The kernel and the one
entry Android DT table are replaced.  No AVB success is claimed: the output is
partition-sized, carries the Samsung SEANDROIDENFORCE marker, and intentionally
has no copied/stale AVB footer.
"""

import argparse
import gzip
import hashlib
import io
import json
import struct
from pathlib import Path

BOOT_MAGIC = b"ANDROID!"
DT_TABLE_MAGIC = 0xD7B7AB1E
AVB_FOOTER_MAGIC = b"AVBf"
SAMSUNG_MARKER = b"SEANDROIDENFORCE"
A31_RAMDISK_IDENTITIES = (
    b"ro.product.bootimage.device=a31\n",
    b"ro.product.bootimage.model=SM-A315F\n",
)


def align(value, page):
    return (value + page - 1) // page * page


def parse_boot_v2(data):
    if data[:8] != BOOT_MAGIC:
        raise ValueError("not an Android boot image")
    u32 = lambda offset: struct.unpack_from("<I", data, offset)[0]
    u64 = lambda offset: struct.unpack_from("<Q", data, offset)[0]
    result = {
        "kernel_size": u32(8),
        "ramdisk_size": u32(16),
        "second_size": u32(24),
        "page_size": u32(36),
        "header_version": u32(40),
        "board": data[48:64].split(b"\0", 1)[0].decode("ascii", "replace"),
        "recovery_dtbo_size": u32(1632),
        "recovery_dtbo_offset": u64(1636),
        "header_size": u32(1644),
        "dtb_size": u32(1648),
        "dtb_addr": u64(1652),
    }
    if result["header_version"] != 2 or result["header_size"] != 1660:
        raise ValueError("A31 packer requires Android boot header v2 / size 1660")
    if result["page_size"] != 2048:
        raise ValueError("A31 packer requires a 2048-byte page")
    page = result["page_size"]
    result["kernel_offset"] = page
    result["ramdisk_offset"] = page + align(result["kernel_size"], page)
    result["second_offset"] = result["ramdisk_offset"] + align(result["ramdisk_size"], page)
    result["dtb_offset"] = result["second_offset"] + align(result["second_size"], page)
    return result


def gzip_image(image):
    if len(image) < 64 or image[56:60] != b"ARMd":
        raise ValueError("replacement kernel is not an uncompressed ARM64 Image")
    stream = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=stream, compresslevel=9, mtime=0) as out:
        out.write(image)
    return stream.getvalue()


def build_dt_table(dtb, page_size=2048):
    if dtb[:4] != b"\xd0\x0d\xfe\xed":
        raise ValueError("replacement DTB has no FDT magic")
    header_size = 32
    entry_size = 32
    entry_offset = header_size
    dtb_offset = header_size + entry_size
    total_size = dtb_offset + len(dtb)
    header = struct.pack(
        ">8I", DT_TABLE_MAGIC, total_size, header_size, entry_size,
        1, entry_offset, page_size, 0,
    )
    entry = struct.pack(">8I", len(dtb), dtb_offset, 0, 0, 0, 0, 0, 0)
    return header + entry + dtb


def boot_id(kernel, ramdisk, second, recovery_dtbo, dt_table):
    digest = hashlib.sha1()
    for part in (kernel, ramdisk, second, recovery_dtbo, dt_table):
        digest.update(part)
        digest.update(struct.pack("<I", len(part)))
    return digest.digest().ljust(32, b"\0")


def build(stock, image, dtb, partition_size=None, layout_profile="stock-partition"):
    info = parse_boot_v2(stock)
    if info["board"] != "SRPSL24A005":
        raise ValueError(f"unexpected A31 board field: {info['board']!r}")
    page = info["page_size"]
    if layout_profile not in ("stock-partition", "working-unpadded"):
        raise ValueError(f"unsupported layout profile: {layout_profile}")
    if partition_size is None:
        partition_size = 33554432 if layout_profile == "working-unpadded" else len(stock)
    if partition_size != 33554432:
        raise ValueError("expected the A31 32 MiB boot partition image")

    kernel = gzip_image(image)
    ro = info["ramdisk_offset"]
    ramdisk = stock[ro:ro + info["ramdisk_size"]]
    if not ramdisk.startswith(b"\x1f\x8b"):
        raise ValueError("stock A31 ramdisk is not gzip-compressed")
    try:
        ramdisk_uncompressed = gzip.decompress(ramdisk)
    except (OSError, EOFError) as error:
        raise ValueError("stock A31 ramdisk gzip stream is invalid") from error
    missing_identities = [
        identity.rstrip(b"\n").decode("ascii")
        for identity in A31_RAMDISK_IDENTITIES
        if identity not in ramdisk_uncompressed
    ]
    if missing_identities:
        raise ValueError(
            "stock ramdisk is not the audited SM-A315F/a31 image: missing "
            + ", ".join(missing_identities)
        )
    second = b""
    recovery_dtbo = b""
    dt_table = build_dt_table(dtb, page)

    header = bytearray(stock[:page])
    struct.pack_into("<I", header, 8, len(kernel))
    struct.pack_into("<I", header, 16, len(ramdisk))
    struct.pack_into("<I", header, 24, 0)
    struct.pack_into("<I", header, 1632, 0)
    struct.pack_into("<Q", header, 1636, 0)
    struct.pack_into("<I", header, 1648, len(dt_table))
    header[576:608] = boot_id(kernel, ramdisk, second, recovery_dtbo, dt_table)

    output = bytearray(header)
    for part in (kernel, ramdisk, second, dt_table):
        output.extend(part)
        output.extend(b"\0" * (align(len(output), page) - len(output)))
    marker_present = layout_profile == "stock-partition"
    if marker_present:
        output.extend(SAMSUNG_MARKER)
    payload_size = len(output)
    if len(output) > partition_size - 64:
        raise ValueError("rebuilt boot payload does not fit the A31 partition")
    if layout_profile == "stock-partition":
        output.extend(b"\0" * (partition_size - len(output)))

    verified = parse_boot_v2(output)
    if verified["kernel_size"] != len(kernel) or verified["dtb_size"] != len(dt_table):
        raise ValueError("rebuilt header verification failed")
    report = {
        "schema": 1,
        "board": info["board"],
        "header_version": info["header_version"],
        "page_size": page,
        "layout_profile": layout_profile,
        "partition_size": partition_size,
        "stock_boot_sha256": hashlib.sha256(stock).hexdigest(),
        "stock_ramdisk_sha256": hashlib.sha256(ramdisk).hexdigest(),
        "stock_ramdisk_identity": "SM-A315F/a31",
        "replacement_image_sha256": hashlib.sha256(image).hexdigest(),
        "compressed_kernel_sha256": hashlib.sha256(kernel).hexdigest(),
        "compressed_kernel_size": len(kernel),
        "replacement_dtb_sha256": hashlib.sha256(dtb).hexdigest(),
        "dt_table_sha256": hashlib.sha256(dt_table).hexdigest(),
        "dt_table_size": len(dt_table),
        "payload_size": payload_size,
        "samsung_marker_present": marker_present,
        "output_size": len(output),
        "output_sha256": hashlib.sha256(output).hexdigest(),
        "avb_footer_present": output[-64:-60] == AVB_FOOTER_MAGIC,
        "signed": False,
        "physical_boot_verified": False,
        "flashable_release": False,
    }
    return bytes(output), report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stock-boot", "--donor-boot", dest="stock_boot", required=True, type=Path)
    parser.add_argument(
        "--layout-profile",
        choices=("stock-partition", "working-unpadded"),
        default="stock-partition",
    )
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--dtb", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    output, report = build(
        args.stock_boot.read_bytes(), args.image.read_bytes(), args.dtb.read_bytes(),
        layout_profile=args.layout_profile,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(output)
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Generate an offline A315F fstab candidate with an adjacent /system EROFS fallback.

AOSP Android 12 first_stage_mount.cpp MountPartition tries adjacent entries
with the same mount point after setting up the first entry's dm-verity device.
Samsung's proprietary init is not proven equivalent. Do not package or flash
this candidate until validated; no AVB, encryption or other flags are changed.
"""
import argparse
import hashlib
import json
from pathlib import Path

STOCK_PIN = "b63a9b3f42af1d2d88398f1b2792a4ebb3d014fd7e59173f933556e88bf4514c"
SYSTEM_ROW = (
    b"system\t/system\text4\tro\t"
    b"wait,,avb=vbmeta,logical,first_stage_mount,"
    b"avb_keys=/avb/q-gsi.avbpubkey:/avb/r-gsi.avbpubkey:/avb/s-gsi.avbpubkey\n"
)

def rows(blob):
    return [line.split() for line in blob.splitlines()
            if line.strip() and not line.lstrip().startswith(b"#")]

def transform(blob, expected_sha256=STOCK_PIN):
    if hashlib.sha256(blob).hexdigest() != expected_sha256:
        raise ValueError("Unexpected stock fstab identity")
    before = rows(blob)
    if len(before) != 48 or any(len(row) != 5 for row in before):
        raise ValueError("Unexpected stock fstab row count or format")
    if sum(row[1] == b"/system" for row in before) != 1:
        raise ValueError("Ambiguous system mount")
    if blob.count(SYSTEM_ROW) != 1:
        raise ValueError("Unexpected system row")
    old = SYSTEM_ROW
    fallback = old.replace(b"\text4\t", b"\terofs\t", 1)
    after_blob = blob.replace(old, old + fallback, 1)
    after = rows(after_blob)
    index = before.index(old.split())
    if after[:index+1] != before[:index+1] or after[index+2:] != before[index+1:]:
        raise ValueError("Other fstab records changed")
    if after[index+1] != [old.split()[0], old.split()[1], b"erofs", *old.split()[3:]]:
        raise ValueError("Fallback flags changed")
    if after_blob.replace(old + fallback, old, 1) != blob:
        raise ValueError("Round trip failed")
    return after_blob, {
        "stock_fstab_sha256": expected_sha256,
        "candidate_sha256": hashlib.sha256(after_blob).hexdigest(),
        "stock_rows": len(before),
        "candidate_rows": len(after),
        "system_filesystems_in_order": ["ext4", "erofs"],
        "all_original_rows_byte_preserved": True,
        "avb_flags_and_keys_unchanged": True,
        "physical_partition_paths_unchanged": True,
        "userdata_flags_unchanged": True,
        "aosp_reference": "android-12.0.0_r1:init/first_stage_mount.cpp:f5c10bbd49eec00c0c6c3f76732a22b13206bdac",
        "samsung_init_runtime_verified": False,
        "ramdisk_repacked": False,
        "flashable": False,
    }

def self_test():
    # Test grammar and rejection paths with a synthetic 48-row fixture.
    blob = b"# fixture\n" + SYSTEM_ROW + b"".join(
        f"part{i}\t/mount{i}\text4\tro\twait,avb\n".encode() for i in range(47))
    pin = hashlib.sha256(blob).hexdigest()
    candidate, report = transform(blob, pin)
    assert report["candidate_rows"] == 49
    assert candidate.count(b"\terofs\t") == 1
    assert candidate.replace(SYSTEM_ROW.replace(b"\text4\t", b"\terofs\t"), b"", 1) == blob
    rejected = [
        (blob, STOCK_PIN),
        (blob + SYSTEM_ROW, hashlib.sha256(blob + SYSTEM_ROW).hexdigest()),
        (blob.replace(b"avb=vbmeta", b"avb=other"), hashlib.sha256(blob.replace(b"avb=vbmeta", b"avb=other")).hexdigest()),
        (candidate, hashlib.sha256(candidate).hexdigest()),
        (blob.replace(b"/mount1\t", b"/system\t"), hashlib.sha256(blob.replace(b"/mount1\t", b"/system\t")).hexdigest()),
    ]
    for data, digest in rejected:
        try:
            transform(data, digest)
        except ValueError:
            continue
        raise AssertionError("accepted malformed or unreviewed input")
    print("PASS: adjacent fallback preserves all original rows; 5 invalid fixtures rejected")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--stock", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--report", type=Path)
    a = p.parse_args()
    if a.self_test:
        self_test()
    else:
        if not all((a.stock, a.out, a.report)):
            p.error("provide --stock, --out, --report")
        if a.stock.resolve() in (a.out.resolve(), a.report.resolve()) or a.out.resolve()==a.report.resolve():
            p.error("use distinct input and output paths")
        data, report = transform(a.stock.read_bytes())
        a.out.write_bytes(data)
        a.report.write_text(json.dumps(report, indent=2)+"\n")

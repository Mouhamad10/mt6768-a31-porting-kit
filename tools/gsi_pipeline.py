#!/usr/bin/env python3
"""Integrated read-only GSI intake: normalize, inspect, optionally extract/audit.
Dynamic super containers can be handled explicitly with --super-image.
No image writes, repacking, flashing, or automatic compatibility conclusions.
"""
import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys

SAFE_LP_PARTITION = re.compile(r"^[A-Za-z0-9_]{1,36}$")


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_tree(tree, out):
    audit_path = out / "system-tree-audit.json"
    audit_text = out / "system-tree-audit.txt"
    command = [
        sys.executable, str(pathlib.Path(__file__).with_name("system_tree_audit.py")),
        str(tree), "--report", str(audit_path), "--props-report", str(audit_text),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "tree audit failed")
    audit = json.loads(audit_path.read_text())
    return {
        "root": audit["root"], "file_count": audit["file_count"],
        "elf_count": audit["elf_count"], "apk_count": audit["apk_count"],
        "apex_count": audit["apex_count"],
        "init_service_count": len(audit["init_services"]),
        "errors": len(audit["errors"]),
        "boot_compatibility": audit.get("boot_compatibility", "NOT ASSESSED"),
        "report": "system-tree-audit.json", "text_report": "system-tree-audit.txt",
    }


def run_pipeline(src, out, limit, system_tree=None, extract_tree=False,
                 super_image=False, lp_slot=0, lp_partition="system", lp_extra_partitions=None):
    src = pathlib.Path(src).resolve()
    out_arg = pathlib.Path(out)
    if out_arg.is_symlink():
        raise ValueError("output directory must not be a symlink")
    out = out_arg.resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError("output directory must be absent or empty")
    if not src.is_file():
        raise ValueError("input file missing")
    if limit <= 0:
        raise ValueError("max-bytes must be positive")
    if src == out or src in out.parents or out in src.parents:
        raise ValueError("input/output paths must not overlap")
    tree = pathlib.Path(system_tree).resolve() if system_tree else None
    if tree and (tree == src or tree in out.parents or out in tree.parents):
        raise ValueError("system-tree and output paths must not overlap")
    if tree and not tree.is_dir():
        raise ValueError("system-tree must be a directory")
    if extract_tree and tree:
        raise ValueError("choose supplied system-tree OR extraction, not both")
    if isinstance(lp_slot, bool) or not isinstance(lp_slot, int) or not 0 <= lp_slot <= 0xFFFFFFFF:
        raise ValueError("LP metadata slot must be an unsigned 32-bit integer")
    if not isinstance(lp_partition, str) or not SAFE_LP_PARTITION.fullmatch(lp_partition):
        raise ValueError("LP partition name must be a safe exact metadata name")
    system_base_name = lp_partition[:-2] if lp_partition.endswith(("_a", "_b")) else lp_partition
    if system_base_name != "system":
        raise ValueError("primary LP partition must be system, system_a, or system_b; use --lp-extra-partition for other partitions")
    if lp_extra_partitions is None:
        extra_partitions = []
    elif isinstance(lp_extra_partitions, (list, tuple)):
        extra_partitions = list(lp_extra_partitions)
    else:
        raise ValueError("additional LP partitions must be supplied as a list")
    if any(not isinstance(name, str) or not SAFE_LP_PARTITION.fullmatch(name) for name in extra_partitions):
        raise ValueError("additional LP partition names must be safe exact metadata names")
    requested_partitions = [lp_partition] + extra_partitions
    if len(set(requested_partitions)) != len(requested_partitions):
        raise ValueError("LP partition selectors must be unique")

    out.mkdir(parents=True, exist_ok=True)
    super_report = None
    if super_image:
        super_dir = out / "super-partitions"
        command = [
            sys.executable,
            str(pathlib.Path(__file__).with_name("super_image_extract.py")),
            str(src), str(super_dir), "--slot", str(lp_slot),
            "--max-bytes", str(limit),
        ]
        for requested_name in requested_partitions:
            command.extend(["--partition", requested_name])
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(
                result.stderr.strip() or result.stdout.strip() or "dynamic super extraction failed"
            )
        super_report_path = super_dir / "super-extraction-report.json"
        super_report = json.loads(super_report_path.read_text())
        extracted = super_report.get("extracted_partitions")
        if not isinstance(extracted, list) or len(extracted) != len(requested_partitions):
            raise RuntimeError("super extraction report does not match the requested partition set")
        selected_by_request = {}
        for requested_name in requested_partitions:
            matches = [item for item in extracted if item.get("name") == requested_name]
            if len(matches) != 1:
                raise RuntimeError(
                    f"cannot resolve exact extracted LP partition {requested_name!r}; "
                    "use the name reported by lpdump"
                )
            selected_by_request[requested_name] = matches[0]
        system_entry = selected_by_request[lp_partition]
        extracted_path = system_entry.get("path")
        if not isinstance(extracted_path, str) or pathlib.PurePosixPath(extracted_path).name != extracted_path:
            raise RuntimeError("super extraction report contains an unsafe output path")
        normalized = super_dir / extracted_path
        if normalized.is_symlink() or not normalized.is_file():
            raise RuntimeError(f"selected logical partition image is missing or unsafe: {extracted_path}")
        system_ext_entries = [
            item for request, item in selected_by_request.items()
            if request == "system_ext" or item.get("name", "").startswith("system_ext_")
        ]
        system_ext_report = {
            "requested": any(request == "system_ext" or request.startswith("system_ext_") for request in requested_partitions),
            "extracted_partitions": [item.get("name") for item in system_ext_entries],
            "merge_status": "NOT_PERFORMED" if system_ext_entries else "NOT_EXTRACTED",
            "reason": "A31 system_ext placement, file_contexts and VINTF must be reviewed before merging",
        }
        normalization = {
            "status": "BYPASSED",
            "reason": "input is a dynamic super container; selected logical partitions were extracted directly",
            "requested_partition": lp_partition,
            "selected_partition": system_entry.get("name"),
            "metadata_slot": lp_slot,
            "image": str(normalized),
        }
    else:
        normdir = out / "normalized"
        command = [
            sys.executable, str(pathlib.Path(__file__).with_name("gsi_extract.py")),
            str(src), str(normdir), "--max-bytes", str(limit),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "normalization failed")
        normalized = normdir / "system.img"
        normalization = json.loads((normdir / "extract-report.json").read_text())

    inspection_path = out / "filesystem-inspection.json"
    inspect_run = subprocess.run([
        sys.executable, str(pathlib.Path(__file__).with_name("gsi_fs_inspect.py")),
        str(normalized), "--json", str(inspection_path),
    ], capture_output=True, text=True)
    if inspect_run.returncode:
        raise RuntimeError(inspect_run.stderr.strip() or "filesystem inspection failed")
    inspect = json.loads(inspection_path.read_text())

    tree_summary = None
    tree_source = None
    if extract_tree:
        tree = out / "extracted-tree"
        tree.mkdir(exist_ok=False)
        extraction = subprocess.run([
            sys.executable, str(pathlib.Path(__file__).with_name("system_image_extract.py")),
            str(normalized), str(tree),
        ], capture_output=True, text=True)
        if extraction.returncode:
            raise RuntimeError(
                extraction.stderr.strip() or extraction.stdout.strip() or "filesystem extraction failed"
            )
        tree_summary = audit_tree(tree, out)
        tree_source = "selected_super_partition_read_only_extraction" if super_image else "normalized_image_read_only_extraction"
    elif tree:
        tree_summary = audit_tree(tree, out)
        tree_source = "user_supplied_tree"

    report = {
        "schema": "a31-gsi-pipeline-report-v5",
        "input": {"path": str(src), "bytes": src.stat().st_size, "sha256": digest(src)},
        "input_container": "android_dynamic_super" if super_image else "system_image_or_archive",
        "normalization": normalization,
        "super_extraction": super_report,
        "system_ext": system_ext_report if super_image else {"requested": False, "extracted_partitions": [], "merge_status": "NOT_APPLICABLE"},
        "filesystem_image": str(normalized),
        "filesystem_inspection": inspect,
        "system_tree_audit": tree_summary,
        "tree_source": tree_source,
        "readiness": {
            "input_normalized": not super_image,
            "system_partition_extracted": super_image,
            "system_ext_partition_extracted": bool(system_ext_entries) if super_image else False,
            "system_ext_merge_performed": False,
            "filesystem_metadata_inspected": inspect.get("inspection") not in ("signature_only", None),
            "filesystem_contents_inventory": bool(tree_summary),
            "vendor_and_device_context_supplied": False,
            "elf_inventory_available": bool(tree_summary),
            "elf_and_vintf_comparisons": False,
            "compatibility_assessment": "insufficient_evidence",
            "boot_test": "not_performed",
        },
        "evidence_gaps": [
            "No A31 vendor/device baseline or VINTF comparison supplied.",
            "No runtime boot, hardware, or service validation performed.",
        ] + (["A separate system_ext image was extracted but deliberately not merged; verify the A31 target mount layout, file_contexts and VINTF first."] if super_image and system_ext_entries else []),
        "safe_next_inputs": [
            "A31 vendor/odm and VINTF/ELF baseline data",
            "Target device build and partition context",
        ],
        "safety": [
            "Input preserved; normalized/extracted data is written to a separate output directory.",
            "No image flashing, super repacking, or automatic system_ext merge.",
            "No compatibility verdict or boot claim.",
        ],
    }
    (out / "pipeline-report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--max-bytes", type=int, default=16 * 1024**3)
    parser.add_argument("--system-tree", help="Optional separately extracted system-side directory to audit")
    parser.add_argument("--extract-tree", action="store_true",
                        help="Explicitly extract the selected filesystem to output/extracted-tree, then audit")
    parser.add_argument("--super-image", action="store_true",
                        help="Treat input as raw or Android-sparse dynamic super.img")
    parser.add_argument("--lp-slot", type=int, default=0,
                        help="LP metadata slot (default: 0; not inferred from the device)")
    parser.add_argument("--lp-partition", default="system",
                        help="Primary logical partition to inspect from super.img (default: system)")
    parser.add_argument("--lp-extra-partition", action="append", default=[],
                        help="Additional logical partition to extract for separate review (repeatable; e.g. system_ext)")
    args = parser.parse_args()
    try:
        report = run_pipeline(
            args.input, args.output, args.max_bytes, args.system_tree,
            args.extract_tree, args.super_image, args.lp_slot, args.lp_partition, args.lp_extra_partition,
        )
        print(json.dumps(report, indent=2))
    except Exception as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()

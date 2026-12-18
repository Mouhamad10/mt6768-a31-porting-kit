#!/usr/bin/env python3
"""Check A31 early-log fixed reservations against the resolved DTB."""
import argparse
import json
import struct
import subprocess
from itertools import combinations
from pathlib import Path

TARGETS = {
    "sec-log-reserve-memory@46c00000",
    "sec-lastklog@46e00000",
    "sec-logger-reserve-memory@47000000",
    "sec-autocomment-reserve-memory@47400000",
    "sec-extrainfo-reserve-memory@47410000",
    "sec-initlog-reserve-memory@47600000",
    "ramoops@4d010000",
}
ROOT = "/reserved-memory"


def decode_reg(cells, address_cells, size_cells):
    if address_cells not in (1, 2) or size_cells not in (1, 2):
        raise ValueError("unsupported reserved-memory cell widths")
    width = address_cells + size_cells
    if not cells or len(cells) % width:
        raise ValueError("malformed fixed reservation reg")
    if any(not 0 <= cell <= 0xffffffff for cell in cells):
        raise ValueError("invalid 32-bit cell")
    def combine(values):
        result = 0
        for cell in values:
            result = (result << 32) | cell
        return result
    ranges = []
    for i in range(0, len(cells), width):
        start = combine(cells[i:i + address_cells])
        size = combine(cells[i + address_cells:i + width])
        if size == 0 or start + size > (1 << (32 * address_cells)):
            raise ValueError("empty or overflowing fixed reservation")
        ranges.append((start, start + size))
    return ranges


def conflicts(regions, targets=TARGETS):
    result = []
    for a, b in combinations(regions, 2):
        if (a["node"] in targets or b["node"] in targets) and max(a["start"], b["start"]) < min(a["end"], b["end"]):
            result.append({"first": a, "second": b})
    return result


def header_reservations(blob):
    if len(blob) < 40:
        raise ValueError("truncated FDT header")
    magic, total, structure, strings, reserve, version, *_ = struct.unpack_from(">10I", blob)
    if magic != 0xd00dfeed or total > len(blob) or total < 40 or version < 17:
        raise ValueError("unsupported or truncated FDT")
    end = min(structure, strings, total)
    if reserve < 40 or reserve % 8 or reserve >= end:
        raise ValueError("invalid FDT reservation offset")
    result = []
    while reserve + 16 <= end:
        address, size = struct.unpack_from(">QQ", blob, reserve)
        reserve += 16
        if address == 0 and size == 0:
            return result
        if size == 0 or address + size > 1 << 64:
            raise ValueError("invalid FDT header reservation range")
        result.append({"node": "fdt-header-reservation-" + str(len(result)),
                       "start": address, "end": address + size})
    raise ValueError("unterminated FDT reservation table")


def header_conflicts(regions, header):
    # An identical duplicated reservation describes the same range. Treat it
    # as evidence, not a conflict; report partial overlap for review.
    return [{"first": a, "second": b} for a in regions if a["node"] in TARGETS
            for b in header if (a["start"], a["end"]) != (b["start"], b["end"])
            and max(a["start"], b["start"]) < min(a["end"], b["end"])]


def audit(dtb):
    def query(*args):
        return subprocess.check_output(["fdtget", *map(str, args)], text=True).split()
    def cells(node, prop):
        return [int(value, 16) for value in query("-t", "x", dtb, node, prop)]
    ac, = cells(ROOT, "#address-cells")
    sc, = cells(ROOT, "#size-cells")
    regions, dynamic, disabled = [], [], []
    for name in query("-l", dtb, ROOT):
        node = ROOT + "/" + name
        props = set(query("-p", dtb, node))
        if "status" in props and query("-t", "s", dtb, node, "status") not in (["okay"], ["ok"]):
            disabled.append(name)
            continue
        if "reg" not in props:
            dynamic.append(name)
            continue
        for start, end in decode_reg(cells(node, "reg"), ac, sc):
            regions.append({"node": name, "start": start, "end": end})
    missing = sorted(TARGETS - {r["node"] for r in regions})
    header = header_reservations(dtb.read_bytes())
    overlap = conflicts(regions) + header_conflicts(regions, header)
    return {
        "schema": 1, "dtb": str(dtb), "address_cells": ac, "size_cells": sc,
        "fixed_regions": regions, "header_reservations": header, "dynamic_or_no_reg": dynamic, "disabled": disabled,
        "missing_targets": missing, "overlaps": overlap,
        "ready": not missing and not overlap,
        "boundary": "Static DT sibling and header reservation ranges only; excludes dynamic allocations and runtime memory validation.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dtb", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = audit(args.dtb)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        report = {"schema": 1, "ready": False, "error": str(exc)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

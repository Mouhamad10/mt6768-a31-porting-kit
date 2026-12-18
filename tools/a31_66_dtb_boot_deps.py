#!/usr/bin/env python3
"""Audit resolved boot-critical providers for the A31 eMMC DT node.

The input is the already-composed DTB.  This does not claim hardware success;
it prevents packaging a candidate whose eMMC clocks, regulator, pinctrl or
interrupt provider cannot even be resolved offline.
"""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path


class Fdt:
    """Read exact node paths from FDT structure tokens.

    libfdt path lookup can treat an omitted unit address as a match for
    an earlier sibling, e.g. /gpio and /gpio@10005000. Preserve exact names.
    """
    def __init__(self, dtb: Path):
        data = dtb.read_bytes()
        if len(data) < 40:
            raise ValueError("truncated FDT header")
        magic, total, off_struct, off_strings, _, version, _, _, strings_size, struct_size = struct.unpack_from(">10I", data)
        if magic != 0xd00dfeed or version < 17 or total > len(data):
            raise ValueError("invalid FDT header")
        end = off_struct + struct_size
        str_end = off_strings + strings_size
        if min(off_struct, off_strings) < 40 or end > total or str_end > total:
            raise ValueError("invalid FDT block bounds")
        self.nodes = {}
        stack = []
        pos = off_struct
        while pos + 4 <= end:
            token, = struct.unpack_from(">I", data, pos)
            pos += 4
            if token == 1:
                stop = data.index(b"\0", pos, end)
                name = data[pos:stop].decode("ascii")
                pos = (stop + 4) & ~3
                if "/" in name or (not stack and name) or (stack and not name):
                    raise ValueError("invalid FDT node name")
                node = "/" if not stack else stack[-1].rstrip("/") + "/" + name
                if node in self.nodes:
                    raise ValueError("duplicate exact FDT node: " + node)
                self.nodes[node] = {}
                stack.append(node)
            elif token == 2:
                if not stack:
                    raise ValueError("unbalanced FDT node")
                stack.pop()
            elif token == 3:
                if not stack or pos + 8 > end:
                    raise ValueError("invalid FDT property")
                size, nameoff = struct.unpack_from(">II", data, pos)
                pos += 8
                if pos + size > end or nameoff >= strings_size:
                    raise ValueError("invalid FDT property bounds")
                first = off_strings + nameoff
                last = data.index(b"\0", first, str_end)
                name = data[first:last].decode("ascii")
                if name in self.nodes[stack[-1]]:
                    raise ValueError("duplicate FDT property: " + name)
                self.nodes[stack[-1]][name] = data[pos:pos + size]
                pos = (pos + size + 3) & ~3
            elif token == 4:
                continue
            elif token == 9:
                if stack or "/" not in self.nodes:
                    raise ValueError("unbalanced FDT structure")
                return
            else:
                raise ValueError("unknown FDT token")
        raise ValueError("unterminated FDT structure")

    def children(self, node: str) -> list[str]:
        if node not in self.nodes:
            raise KeyError(node)
        prefix = node.rstrip("/") + "/"
        return [path[len(prefix):] for path in self.nodes
                if path.startswith(prefix) and path != node
                and "/" not in path[len(prefix):]]

    def strings(self, node: str, prop: str) -> list[str]:
        value = self.nodes[node][prop]
        if not value:
            return []
        if not value.endswith(b"\0"):
            raise ValueError("unterminated FDT string property: " + prop)
        return [part.decode("ascii") for part in value[:-1].split(b"\0")]

    def cells(self, node: str, prop: str) -> list[int]:
        value = self.nodes[node][prop]
        if len(value) % 4:
            raise ValueError("invalid FDT cell property: " + prop)
        return list(struct.unpack(">" + "I" * (len(value) // 4), value))


def all_nodes(fdt: Fdt, node: str = "/") -> list[str]:
    found = [node]
    for child in fdt.children(node):
        path = f"/{child}" if node == "/" else f"{node}/{child}"
        found.extend(all_nodes(fdt, path))
    return found


def optional_cells(fdt: Fdt, node: str, prop: str) -> list[int]:
    try:
        return fdt.cells(node, prop)
    except KeyError:
        return []


def optional_strings(fdt: Fdt, node: str, prop: str) -> list[str]:
    try:
        return fdt.strings(node, prop)
    except KeyError:
        return []


def provider_map(fdt: Fdt) -> dict[int, str]:
    providers = {}
    for node in all_nodes(fdt):
        values = optional_cells(fdt, node, "phandle") or optional_cells(
            fdt, node, "linux,phandle"
        )
        if values:
            if len(values) != 1 or values[0] in (0, 0xffffffff):
                raise ValueError(f"invalid phandle at {node}")
            if values[0] in providers:
                raise ValueError(f"duplicate phandle {values[0]:x}: {providers[values[0]]} and {node}")
            providers[values[0]] = node
    return providers


def provider_record(fdt: Fdt, providers: dict[int, str], phandle: int) -> dict:
    path = providers.get(phandle)
    if path is None:
        return {"phandle": phandle, "path": None, "valid": False, "reason": "missing"}
    lineage = []
    current = path
    while True:
        lineage.append(current)
        if current == "/":
            break
        current = current.rsplit("/", 1)[0] or "/"
    disabled_at = []
    compatible = []
    compatible_owner = None
    for candidate in lineage:
        status = optional_strings(fdt, candidate, "status")
        if status and status not in (["okay"], ["ok"]):
            disabled_at.append(candidate)
        if not compatible:
            compatible = optional_strings(fdt, candidate, "compatible")
            if compatible:
                compatible_owner = candidate
    enabled = not disabled_at
    valid = enabled and bool(compatible)
    return {
        "phandle": phandle,
        "path": path,
        "status": "okay (implicit through ancestry)" if enabled else "disabled",
        "compatible": compatible,
        "compatible_owner": compatible_owner,
        "disabled_at": disabled_at,
        "valid": valid,
        "reason": "ok" if valid else "disabled-or-no-compatible",
    }


def clock_phandles(fdt: Fdt, node: str, providers: dict[int, str]) -> list[int]:
    cells = fdt.cells(node, "clocks")
    result = []
    index = 0
    while index < len(cells):
        phandle = cells[index]
        result.append(phandle)
        path = providers.get(phandle)
        if path is None:
            index += 1
            continue
        count = fdt.cells(path, "#clock-cells")[0]
        index += 1 + count
    if index != len(cells):
        raise ValueError("malformed clocks property")
    return result


def inherited_interrupt_parent(fdt: Fdt, node: str) -> int:
    current = node
    while True:
        values = optional_cells(fdt, current, "interrupt-parent")
        if values:
            return values[0]
        if current == "/":
            raise ValueError("no inherited interrupt-parent")
        current = current.rsplit("/", 1)[0] or "/"


def audit(fdt: Fdt, node: str = "/mmc@11230000") -> dict:
    providers = provider_map(fdt)
    required = {
        "clocks": clock_phandles(fdt, node, providers),
        "pinctrl-0": fdt.cells(node, "pinctrl-0"),
        "vmmc-supply": fdt.cells(node, "vmmc-supply"),
        "interrupt-parent": [inherited_interrupt_parent(fdt, node)],
    }
    if not fdt.cells(node, "interrupts"):
        raise ValueError("eMMC interrupts property is empty")
    names = fdt.strings(node, "clock-names")
    if not names:
        raise ValueError("eMMC clock-names property is empty")
    if all(value in providers for value in required["clocks"]) and len(names) != len(required["clocks"]):
        raise ValueError("eMMC clock-names count differs from clock specifier count")
    for name, values in required.items():
        if not values:
            raise ValueError(f"eMMC {name} property is empty")
    if len(required["vmmc-supply"]) != 1:
        raise ValueError("eMMC vmmc-supply must be one phandle")
    resolved = {
        name: [provider_record(fdt, providers, value) for value in values]
        for name, values in required.items()
    }
    failures = [
        f"{name}:{entry['phandle']:x}"
        for name, entries in resolved.items()
        for entry in entries
        if not entry["valid"]
    ]
    return {
        "schema": 1,
        "mode": "offline-resolved-dtb-provider-audit",
        "node": node,
        "dependencies": resolved,
        "summary": {
            "provider_count": sum(map(len, resolved.values())),
            "failures": failures,
            "pass": not failures,
            "physical_storage_verified": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dtb", required=True, type=Path)
    parser.add_argument("--node", default="/mmc@11230000")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = audit(Fdt(args.dtb), args.node)
    except (KeyError, ValueError, OSError, struct.error) as error:
        report = {
            "schema": 1,
            "mode": "offline-resolved-dtb-provider-audit",
            "node": args.node,
            "dependencies": {},
            "summary": {
                "provider_count": 0,
                "failures": [str(error)],
                "pass": False,
                "physical_storage_verified": False,
            },
        }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0 if report["summary"]["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

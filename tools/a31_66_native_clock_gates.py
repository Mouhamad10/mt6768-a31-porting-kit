#!/usr/bin/env python3
"""Compile-only native top/infra gate clock adaptation, pinned MT6768 data."""
import argparse
import hashlib
import json
import re
from pathlib import Path

SOURCE_PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"
HEADER_PIN = "eea69cc2653d2c4acfaff2cd05534c1f3d6d6a148917e8060729c1f56a668145"
TABLES = {"top_clks": (14, "CLK_TOP_NR_CLK"), "ifr_clks": (86, "CLK_IFR_NR_CLK")}
KEYS = ("TOP0", "TOP1", "IFR0", "IFR1", "IFR2", "IFR3", "IFR4", "IFR5")
NATIVE_OPS = {"setclr", "setclr_inv", "no_setclr", "no_setclr_inv"}


def checked(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"unreviewed {path}")
    return raw.decode()


def generate(source, binding):
    source = re.sub(r'/\*.*?\*/|//[^\n]*', '', source, flags=re.S)
    ids = {k: int(v, 0) for k, v in re.findall(
        r'(?m)^#define\s+(CLK_\w+)\s+(0x[0-9a-fA-F]+|\d+)\s*$', binding)}
    chunks = ['/* MT6768 native gates, non-registering compile candidate. */',
              '#include <linux/clk-provider.h>', '#include <linux/kernel.h>',
              '#include "clk-gate.h"', '#include <dt-bindings/clock/mt6768-clk.h>']
    ops = {}
    # Parse entire preprocessor definitions, including continued lines.
    source = re.sub(r'\\\r?\n', ' ', source)
    for key in KEYS:
        regs = key.lower() + '_cg_regs'
        declaration, = re.findall(r'static const struct mtk_gate_regs ' + regs +
                                   r'\s*=\s*\{[^{}]*\};', source)
        macro, = re.findall(r'(?m)^#define[ \t]+GATE_' + key + r'\([^\n]*?\)[ \t]*(.*)$', source)
        matches = re.findall(r'&mtk_clk_gate_ops_(\w+)\b', macro)
        if len(matches) != 1 or matches[0] not in NATIVE_OPS or f'&{regs}' not in macro:
            raise ValueError("unreviewed gate operation " + key + ": " + macro)
        ops[key] = matches[0]
        chunks.append(declaration)
    report = {}
    for table, (count, limit) in TABLES.items():
        body, = re.findall(r'static const struct mtk_gate ' + table +
                           r'\[\]\s*=\s*\{(.*?)\};', source, re.S)
        pattern = re.compile(r'\bGATE_(\w+)\s*\(\s*(CLK_\w+)\s*,\s*("[^"]+")\s*,\s*("[^"]+")\s*,\s*(\d+)\s*\)\s*,?')
        rows = list(pattern.finditer(body))
        if len(rows) != count or pattern.sub('', body).strip():
            raise ValueError("unreviewed gate rows " + table)
        seen = set()
        chunks.append(f"static const struct mtk_gate {table}[] = {{")
        for row in rows:
            key, ident, name, parent, shift = row.groups()
            value = ids[ident]
            if value in seen or not 0 <= value < ids[limit] or not 0 <= int(shift) < 32:
                raise ValueError("invalid gate " + ident)
            seen.add(value)
            chunks.append(f" GATE_MTK({ident}, {name}, {parent}, &{key.lower()}_cg_regs, {shift}, &mtk_clk_gate_ops_{ops[key]}),")
        chunks += ["};",
                   f"static int __used a31_register_{table}(struct device *dev, struct device_node *node, struct clk_hw_onecell_data *data)",
                   "{", f" return mtk_clk_register_gates(dev, node, {table}, ARRAY_SIZE({table}), data);", "}"]
        report[table] = {"entries": count, "provider_size": ids[limit], "ids": sorted(seen)}
    report["gate_operations"] = ops
    return "\n".join(chunks) + "\n", report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "binding", "output", "report"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    code, report = generate(checked(a.source, SOURCE_PIN), checked(a.binding, HEADER_PIN))
    a.output.write_text(code)
    a.report.write_text(json.dumps({"tables": report, "provider_registered": False}, indent=2) + "\n")


if __name__ == "__main__":
    main()

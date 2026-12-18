#!/usr/bin/env python3
"""Port remaining MT6768 peripheral gates using matching stock/donor tables.

Compile-only: parent clocks, runtime power domains, and provider activation
are independently gated. Do not copy vendor force-enable/disable sequences.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from a31_66_native_clock_pll import PIN, STOCK_BLOB, HEADER_PIN

TABLES = {
    "mm": ("MM", 32), "mfgcfg": ("MFGCFG", 1), "gce": ("GCE", 1),
    "peri": ("PERI", 1), "audio": ("AUDIO", 12),
    **{name: (name.upper(), 1) for name in
       ("mipi0a", "mipi0b", "mipi1a", "mipi1b", "mipi2a", "mipi2b")},
    "venc": ("VENC", 3), "vdec": ("VDEC", 4), "cam": ("CAM", 9),
    "img": ("IMG", 5),
}
OPS = {"setclr", "setclr_inv", "no_setclr", "no_setclr_inv"}


def normalize(s):
    s = re.sub(r'/\*.*?\*/|//[^\n]*', '', s, flags=re.S)
    return re.sub(r'\\\r?\n', ' ', s)


def compact(s):
    return re.sub(r'\s+', '', s)


def extract(s, regex):
    result, = re.findall(regex, s, re.S)
    return result


def generate(donor, stock, header):
    if hashlib.sha256(donor).hexdigest() != PIN or hashlib.sha256(header).hexdigest() != HEADER_PIN:
        raise ValueError("unreviewed donor or binding")
    if hashlib.sha1(b"blob " + str(len(stock)).encode() + b"\0" + stock).hexdigest() != STOCK_BLOB:
        raise ValueError("unreviewed stock")
    d, s = [normalize(raw.decode()) for raw in (donor, stock)]
    ids = {k: int(v) for k, v in re.findall(r'(?m)^#define\s+(CLK_\w+)\s+(\d+)\s*$', header.decode())}
    chunks = ['/* SPDX-License-Identifier: GPL-2.0-only */',
              '/* MT6768 gate data derived from pinned MediaTek/Samsung sources. */',
              '#include <linux/clk-provider.h>', '#include <linux/kernel.h>',
              '#include "clk-gate.h"', '#include <dt-bindings/clock/mt6768-clk.h>']
    pattern = re.compile(r'\bGATE_(\w+)\s*\(\s*(CLK_\w+)\s*,\s*("[^"]+")\s*,\s*("[^"]+")\s*,\s*(\d+)\s*\)\s*,?')
    report = {}
    regs_done = set()
    names = set()
    for table, (prefix, count) in TABLES.items():
        regex = r'static const struct mtk_gate ' + table + r'_clks\[\]\s*(?:__initconst\s*)?=\s*\{(.*?)\};'
        body, stock_body = [extract(src, regex) for src in (d, s)]
        if compact(body) != compact(stock_body):
            raise ValueError("stock and donor gate table differs: " + table)
        rows = list(pattern.finditer(body))
        if len(rows) != count or pattern.sub('', body).strip() or ids["CLK_" + prefix + "_NR_CLK"] != count:
            raise ValueError("unexpected inventory: " + table)
        defs = []
        seen = set()
        fields = set()
        parents = set()
        for row in rows:
            macro, ident, name, parent, shift = row.groups()
            regex = r'(?m)^#define[ \t]+GATE_' + macro + r'\([^\n]*?\)[ \t]*([^\n]*)$'
            m, sm = [extract(src, regex) for src in (d, s)]
            if compact(m) != compact(sm):
                raise ValueError("gate macro changed " + macro)
            regs, = re.findall(r'\.regs\s*=\s*&(\w+)', m)
            op, = re.findall(r'\.ops\s*=\s*&mtk_clk_gate_ops_(\w+)', m)
            expected = "{.id=_id,.name=_name,.parent_name=_parent,.regs=&" + regs + ",.shift=_shift,.ops=&mtk_clk_gate_ops_" + op + ",}"
            if compact(m) != expected or op not in OPS:
                raise ValueError("unreviewed macro " + macro)
            regex = r'static const struct mtk_gate_regs ' + regs + r'\s*=\s*\{[^{}]*\};'
            decl, stock_decl = [extract(src, regex) for src in (d, s)]
            if compact(decl) != compact(stock_decl):
                raise ValueError("gate register map differs: " + regs)
            offsets = dict((k, int(v, 16)) for k, v in re.findall(r'\.(\w+)\s*=\s*(0x[0-9a-fA-F]+)', decl))
            if set(offsets) != {"sta_ofs", "set_ofs", "clr_ofs"} or any(v % 4 or v > 0xffc for v in offsets.values()):
                raise ValueError("register layout outside reviewed window: " + regs)
            if regs not in regs_done:
                chunks.append(decl)
                regs_done.add(regs)
            index = ids[ident]
            field = (regs, int(shift))
            if index in seen or not 0 <= index < count or not 0 <= int(shift) < 32 or name in names or field in fields:
                raise ValueError("duplicate or out-of-range gate " + ident)
            seen.add(index)
            fields.add(field)
            names.add(name)
            parents.add(parent.strip('"'))
            defs.append(f" GATE_MTK({ident}, {name}, {parent}, &{regs}, {shift}, &mtk_clk_gate_ops_{op}),")
        chunks += [f"static const struct mtk_gate {table}_clks[] = {{", *defs, "};",
                   f"static int __used a31_register_{table}_clks(struct device *dev, struct device_node *node, struct clk_hw_onecell_data *data)",
                   "{", f" return mtk_clk_register_gates(dev, node, {table}_clks, ARRAY_SIZE({table}_clks), data);", "}"]
        report[table] = {"entries": count, "ids": sorted(seen), "parents": sorted(parents)}
    if len(names) != 74:
        raise ValueError("unexpected total")
    return "\n".join(chunks) + "\n", {"candidate_entries": len(names),
        "tables": report, "stock_donor_tables_match": True,
        "provider_registered": False, "hardware_verified": False, "flashable": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("donor", "stock", "header", "output", "report"):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    source, report = generate(a.donor.read_bytes(), a.stock.read_bytes(), a.header.read_bytes())
    a.output.write_text(source)
    a.report.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()

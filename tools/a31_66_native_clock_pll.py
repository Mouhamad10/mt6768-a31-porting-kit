#!/usr/bin/env python3
"""Port pinned MT6768 PLL and APMIXED gates to native ACK structures.

Keep symbolic PLL flags (their numeric values differ between frameworks).
MSDCPLL has a cross-PLL post-divider address in both donor and stock; it
is deliberately excluded from the callable registration subset pending
hardware review. No provider or driver is registered by this file.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"
STOCK_BLOB = "a6a64b0f444b72c0d93de1f2931b3cfeae89629d"
HEADER_PIN = "eea69cc2653d2c4acfaff2cd05534c1f3d6d6a148917e8060729c1f56a668145"


def clean(s):
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", s, flags=re.S)


def pll_rows(source):
    body, = re.findall(r"static const struct mtk_pll_data plls\[\]\s*=\s*\{(.*?)\};", clean(source), re.S)
    pattern = re.compile(r"\bPLL\s*\(([^;]*?)\)\s*,", re.S)
    # Match balanced invocations, not the nested BIT(0) or flags expression.
    rows = []
    pos = 0
    while pos < len(body):
        match = re.match(r"\s*PLL\s*\(", body[pos:])
        if not match:
            if body[pos:].strip():
                raise ValueError("unexpected PLL table tail")
            break
        start = pos + match.end()
        depth = 1
        end = start
        while depth:
            ch = body[end]
            depth += (ch == "(") - (ch == ")")
            end += 1
        args = [" ".join(a.split()) for a in body[start:end-1].split(",")]
        if len(args) != 15:
            raise ValueError("unexpected PLL initializer")
        rows.append(args)
        comma = re.match(r"\s*,", body[end:])
        if not comma:
            raise ValueError("missing PLL separator")
        pos = end + comma.end()
    return rows


def generate(raw, stock, header):
    if hashlib.sha256(raw).hexdigest() != PIN or hashlib.sha256(header).hexdigest() != HEADER_PIN:
        raise ValueError("unreviewed donor source or binding")
    if hashlib.sha1(b"blob " + str(len(stock)).encode() + b"\0" + stock).hexdigest() != STOCK_BLOB:
        raise ValueError("unreviewed stock source")
    source = raw.decode()
    rows = pll_rows(source)
    if len(rows) != 10 or rows != pll_rows(stock.decode()):
        raise ValueError("stock and donor PLL inventory differs")
    ids = {k: int(v) for k, v in re.findall(r"(?m)^#define\s+(CLK_APMIXED_\w+)\s+(\d+)\s*$", header.decode())}
    chunks = ['/* Native MT6768 PLL and APMIXED compile-only candidate. */',
              '#include <linux/clk-provider.h>', '#include <linux/kernel.h>',
              '#include "clk-pll.h"', '#include "clk-gate.h"',
              '#include <dt-bindings/clock/mt6768-clk.h>',
              'static const struct mtk_pll_data a31_plls[] = {']
    keys = ("id","name","reg","pwr_reg","en_mask","flags","pcwbits","pcwibits",
            "pd_reg","pd_shift","tuner_reg","tuner_en_reg","tuner_en_bit","pcw_reg","pcw_shift")
    seen = set()
    blocked = []
    for args in rows:
        row = dict(zip(keys, args))
        ident = row["id"]
        index = ids[ident]
        if index in seen or not 0 <= index < 10:
            raise ValueError("invalid PLL id")
        seen.add(index)
        if row["flags"] not in ("0", "PLL_AO", "HAVE_RST_BAR", "(HAVE_RST_BAR | PLL_AO)"):
            raise ValueError("unreviewed PLL flags")
        reg, power, pd, pcw = (int(row[k], 0) for k in ("reg","pwr_reg","pd_reg","pcw_reg"))
        if not reg < power or not reg <= pcw < power or any(v % 4 for v in (reg,power,pd,pcw)):
            raise ValueError("invalid PLL register range")
        if not reg <= pd < power:
            if ident != "CLK_APMIXED_MSDCPLL" or pd != 0x320:
                raise ValueError("unexpected cross-PLL divider")
            blocked.append({"id":ident,"pd_reg":row["pd_reg"],"reason":"stock and donor post-divider overlaps MMPLL"})
            continue
        chunks.append(" { " + ", ".join(f".{k} = {v}" for k,v in row.items())
                      + ", .rst_bar_mask = BIT(23), .fmin = 1500000000UL, .fmax = 3800000000UL },")
    if len(blocked) != 1 or len(seen) != 10:
        raise ValueError("unexpected PLL exclusions")
    chunks += ["};", "static int __used a31_register_plls(struct device_node *node, struct clk_hw_onecell_data *data)",
               "{ return mtk_clk_register_plls(node, a31_plls, ARRAY_SIZE(a31_plls), data); }"]
    s = clean(source)
    regs, = re.findall(r"static const struct mtk_gate_regs apmixed_cg_regs\s*=\s*\{[^{}]*\};", s)
    if set(re.findall(r"\.(\w+)\s*=\s*(0x\w+)", regs)) != {("set_ofs","0x14"),("clr_ofs","0x14"),("sta_ofs","0x14")}:
        raise ValueError("unexpected APMIXED gate registers")
    macro, = re.findall(r"(?m)^#define GATE_APMIXED\([^\n]*?\)[ \t]*(.*)$", re.sub(r"\\\r?\n", " ", s))
    if "&mtk_clk_gate_ops_no_setclr_inv," not in macro or "&apmixed_cg_regs" not in macro:
        raise ValueError("unexpected APMIXED gate operation")
    body, = re.findall(r"static const struct mtk_gate apmixed_clks\[\]\s*=\s*\{(.*?)\};", s, re.S)
    pat = re.compile(r'GATE_APMIXED\(\s*(CLK_\w+),\s*("[^"]+"),\s*("[^"]+"),\s*(\d+)\s*\)\s*,?')
    gates = list(pat.finditer(body))
    if len(gates) != 10 or pat.sub("", body).strip():
        raise ValueError("unexpected APMIXED gate inventory")
    chunks += [regs, "static const struct mtk_gate a31_apmixed_gates[] = {"]
    for match in gates:
        ident,name,parent,shift = match.groups()
        index = ids[ident]
        if index in seen or not 12 <= index < ids["CLK_APMIXED_NR_CLK"] or not 0 <= int(shift) < 32:
            raise ValueError("invalid APMIXED gate")
        seen.add(index)
        chunks.append(f" GATE_MTK({ident}, {name}, {parent}, &apmixed_cg_regs, {shift}, &mtk_clk_gate_ops_no_setclr_inv),")
    chunks += ["};", "static int __used a31_register_apmixed_gates(struct device *dev, struct device_node *node, struct clk_hw_onecell_data *data)",
               "{ return mtk_clk_register_gates(dev, node, a31_apmixed_gates, ARRAY_SIZE(a31_apmixed_gates), data); }"]
    registered = seen - {ids[item["id"]] for item in blocked}
    return "\n".join(chunks)+"\n", {"pll_source":10,"pll_candidate":9,"apmixed_gates":10,"blocked":blocked,
                                    "missing_apmixed_ids":sorted(set(range(ids["CLK_APMIXED_NR_CLK"]))-registered),
                                    "provider_registered":False,"flashable":False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source","stock","header","output","report"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    code, report = generate(a.source.read_bytes(),a.stock.read_bytes(),a.header.read_bytes())
    a.output.write_text(code)
    a.report.write_text(json.dumps(report,indent=2)+"\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Adapt eight MT6768 audio composites and explicitly preserve stock TOP ID 0."""
import argparse
import hashlib
import json
import re
from pathlib import Path

PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"


def generate(raw, fixed, binding):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unreviewed donor")
    s = re.sub(r'/\*.*?\*/|//[^\n]*', '', raw.decode(), flags=re.S)
    ids = dict(re.findall(r'(?m)^#define\s+(CLK_\w+)\s+(\d+)\s*$', binding))
    if ids["CLK_TOP_CLK26M"] != "0" or ids["CLK_TOP_SYSPLL"] != "0":
        raise ValueError("unexpected ID 0 binding")
    old = 'FACTOR_FLAGS(CLK_TOP_SYSPLL, "syspll_ck", "mainpll", 1, 1, 0),'
    if fixed.count(old) != 1 or fixed.count('FIXED_CLK(CLK_TOP_CLK26M, "clk_26m_ck", "clk26m", 26000000),') != 1:
        raise ValueError("unexpected fixed clock candidate")
    # Stock registers fixed clocks first and skips already populated IDs.
    # Do not renumber the published binding or override its 26 MHz clock.
    fixed = fixed.replace(old, '/* ID 0 already belongs to clk_26m_ck in stock. */')
    body, = re.findall(r'static const struct mtk_composite top_audmuxes\[\]\s*=\s*\{(.*?)\};', s, re.S)
    pattern = re.compile(r'\b(MUX|DIV_GATE)\s*\(([^()]*)\)\s*,?')
    rows = list(pattern.finditer(body))
    if len(rows) != 8 or pattern.sub('', body).strip():
        raise ValueError("unreviewed composite inventory")
    chunks = ['/* Compile-only audio composite adaptation. */',
              '#include <linux/clk-provider.h>', '#include <linux/kernel.h>',
              '#include "clk-mtk.h"', '#include <dt-bindings/clock/mt6768-clk.h>']
    seen = set()
    defs = []
    for row in rows:
        kind = row[1]
        args = [a.strip() for a in row[2].split(',')]
        index = int(ids[args[0]])
        if index in seen or not 0 <= index < int(ids["CLK_TOP_NR_CLK"]):
            raise ValueError("invalid composite ID")
        seen.add(index)
        if kind == "MUX":
            if len(args) != 6 or args[3] != "0x320" or args[5] != "1" or not 8 <= int(args[4]) <= 11:
                raise ValueError("unexpected audio mux fields")
            parent = args[2]
            decl, = re.findall(r'static const char \* const ' + parent + r'\[\]\s*=\s*\{[^{}]*\};', s)
            chunks.append(decl)
        else:
            if len(args) != 8 or args[3] != "0x320" or args[5:7] != ["0x324","8"] or not 2 <= int(args[4]) <= 5 or int(args[7]) not in (0,8,16,24):
                raise ValueError("unexpected audio divider fields")
        defs.append(" " + kind + "(" + ", ".join(args) + "),")
    chunks += ['static const struct mtk_composite a31_audio_composites[] = {', *defs, '};',
               'static int __used a31_register_audio_composites(struct device *dev, void __iomem *base, spinlock_t *lock, struct clk_hw_onecell_data *data)',
               '{ return mtk_clk_register_composites(dev, a31_audio_composites, ARRAY_SIZE(a31_audio_composites), base, lock, data); }']
    return fixed, "\n".join(chunks)+"\n", {"audio_composites":8,"ids":sorted(seen),
        "top_id_0":"clk_26m_ck","excluded_duplicate":"CLK_TOP_SYSPLL",
        "provider_registered":False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source","fixed","binding","fixed_out","audio_out","report"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    fixed, audio, report = generate(a.source.read_bytes(),a.fixed.read_text(),a.binding.read_text())
    a.fixed_out.write_text(fixed)
    a.audio_out.write_text(audio)
    a.report.write_text(json.dumps(report,indent=2)+"\n")


if __name__ == "__main__":
    main()

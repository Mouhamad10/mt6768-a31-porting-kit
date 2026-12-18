#!/usr/bin/env python3
"""Compile-only migration of pinned MT6768 fixed clocks and factors to ACK."""
import argparse
import hashlib
from pathlib import Path
import re

PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"


def resolve_ids(fixed, factors, header):
    # Preserve the donor's fixed-first registration and skip occupied slot 0.
    definitions = {}
    clean = re.sub(r'/\*.*?\*/|//[^\n]*', '', header, flags=re.S)
    for line in clean.splitlines():
        match = re.fullmatch(r'\s*#define\s+(CLK_TOP_\w+)\s+(0[xX][0-9a-fA-F]+|\d+)\s*', line)
        if not match:
            continue
        name, value = match.groups()
        if name in definitions:
            raise ValueError("duplicate binding definition: " + name)
        definitions[name] = int(value, 16 if value.lower().startswith("0x") else 10)
    expected = ("CLK_TOP_CLK26M", "CLK_TOP_SYSPLL")
    if any(definitions.get(name) != 0 for name in expected):
        raise ValueError("expected original slot-zero alias missing")
    seen = {}
    kept = []
    skipped = []
    for e in fixed + factors:
        idx = definitions[e[0]]
        if not 0 <= idx < definitions["CLK_TOP_NR_CLK"]:
            raise ValueError("clock ID outside provider range")
        if idx in seen:
            if (seen[idx], e[0]) != expected or e not in factors:
                raise ValueError("unexpected numeric clock collision")
            skipped.append(e[0])
            continue
        seen[idx] = e[0]
        if e in factors:
            kept.append(e)
    if skipped != [expected[1]]:
        raise ValueError("expected exactly one slot-zero alias")
    return kept, skipped


def generate(raw, header):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unexpected donor source")
    s = re.sub(r'/\*.*?\*/|//[^\n]*', '', raw.decode(), flags=re.S)
    fixed, = re.findall(r'static const struct mtk_fixed_clk fixed_clks\[\] = \{(.*?)\n\};', s, re.S)
    factors, = re.findall(r'static const struct mtk_fixed_factor top_divs\[\] = \{(.*?)\n\};', s, re.S)
    p = r'FIXED_CLK\(\s*(CLK_TOP_\w+)\s*,\s*("[^"]+")\s*,\s*("[^"]+"|NULL)\s*,\s*(\d+)\s*\)\s*,'
    q = r'FACTOR\(\s*(CLK_TOP_\w+)\s*,\s*("[^"]+")\s*,\s*("[^"]+")\s*,\s*(\d+)\s*,\s*(\d+)\s*\)\s*,'
    a, b = re.findall(p, fixed), re.findall(q, factors)
    if len(a) != 3 or len(b) != 75 or re.sub(p, '', fixed).strip() or re.sub(q, '', factors).strip():
        raise ValueError("unsupported top clock table")
    ids = [e[0] for e in a + b]
    names = [e[1] for e in a + b]
    if len(set(ids)) != 78 or len(set(names)) != 78:
        raise ValueError("duplicate top clock ID or name")
    if any(int(e[3]) <= 0 for e in a) or any(int(e[3]) <= 0 or int(e[4]) <= 0 for e in b):
        raise ValueError("invalid rate or factor")
    b, skipped = resolve_ids(a, b, header)
    ids = [e[0] for e in a + b]
    lines = ["// SPDX-License-Identifier: GPL-2.0",
             "/* Derived from MediaTek Inc. 2019 MT6768 clock tables. Compile only. */",
             "#include <linux/clk-provider.h>", "#include <linux/module.h>",
             '#include "clk-mtk.h"', "#include <dt-bindings/clock/mt6768-clk.h>",
             "static const struct mtk_fixed_clk fixed_clks[] = {"]
    lines += ["    FIXED_CLK(" + ", ".join(e) + ")," for e in a]
    lines += ["};", "static const struct mtk_fixed_factor top_divs[] = {"]
    # Donor FACTOR has flags=0, while ACK FACTOR defaults to CLK_SET_RATE_PARENT.
    # Preserve the donor behavior rather than silently propagating rate changes.
    lines += ["    FACTOR_FLAGS(" + ", ".join(e) + ", 0)," for e in b]
    lines += ["};"]
    lines += [f"static_assert({i} >= 0 && {i} < CLK_TOP_NR_CLK);" for i in ids]
    lines += ["static void __maybe_unused check_ids(int id) { switch (id) {"] + [f"case {i}:" for i in ids] + ["break; }}"]
    lines.append("""
static int __used a31_top_fixed_register(struct clk_hw_onecell_data *data)
{
    int ret;
    ret = mtk_clk_register_fixed_clks(fixed_clks, ARRAY_SIZE(fixed_clks), data);
    if (ret)
        return ret;
    ret = mtk_clk_register_factors(top_divs, ARRAY_SIZE(top_divs), data);
    if (ret)
        mtk_clk_unregister_fixed_clks(fixed_clks, ARRAY_SIZE(fixed_clks), data);
    return ret;
}

static void __used a31_top_fixed_unregister(struct clk_hw_onecell_data *data)
{
    mtk_clk_unregister_factors(top_divs, ARRAY_SIZE(top_divs), data);
    mtk_clk_unregister_fixed_clks(fixed_clks, ARRAY_SIZE(fixed_clks), data);
}
MODULE_LICENSE("GPL");
""")
    return "\n".join(lines)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--bindings", required=True, type=Path)
    args = p.parse_args()
    args.output.write_text(generate(args.source.read_bytes(), args.bindings.read_text()))

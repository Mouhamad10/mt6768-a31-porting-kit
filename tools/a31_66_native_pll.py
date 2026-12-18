#!/usr/bin/env python3
"""Compile-only native ACK PLL table probe. Does not register a device."""
import argparse
import hashlib
from pathlib import Path
import re

PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"


def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unexpected donor revision")
    source = raw.decode()
    start = source.index("#define MT6768_PLL_FMAX")
    table_start = source.index("static const struct mtk_pll_data plls[]", start)
    end = source.index("\n};", table_start) + 3
    block = source[start:end]
    ids = re.findall(r'\bPLL\((CLK_APMIXED_\w+),', block)
    if len(ids) != 10 or len(set(ids)) != 10:
        raise ValueError("unexpected PLL table")
    # Retain the pinned initializer data, using the native symbolic flags.
    # No direct PLL control writes or donor helper implementation is imported.
    # MSDCPLL's original post-divider address is intentionally not corrected
    # without A31 hardware evidence. This is NOT a boot-ready PLL driver.
    lines = ["// SPDX-License-Identifier: GPL-2.0",
             "/* Derived from MediaTek Inc. 2019 MT6768 PLL table. Compile only. */",
             "#include <linux/clk-provider.h>", "#include <linux/module.h>",
             '#include "clk-pll.h"',
             "#include <dt-bindings/clock/mt6768-clk.h>",
             '#include "clk-mtk.h"', block]
    lines += [f"static_assert({i} >= 0 && {i} < CLK_APMIXED_NR_CLK);" for i in ids]
    lines += ["static void __maybe_unused check_ids(int id) { switch (id) {"] + [f"case {i}:" for i in ids] + ["break; }}"]
    lines.append("""
static int __used a31_plls_register(struct device_node *node,
                                   struct clk_hw_onecell_data *data)
{
    return mtk_clk_register_plls(node, plls, ARRAY_SIZE(plls), data);
}

static void __used a31_plls_unregister(struct clk_hw_onecell_data *data)
{
    mtk_clk_unregister_plls(plls, ARRAY_SIZE(plls), data);
}
MODULE_LICENSE("GPL");
""")
    return "\n".join(lines)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.write_text(generate(args.source.read_bytes()))

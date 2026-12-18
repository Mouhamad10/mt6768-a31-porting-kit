#!/usr/bin/env python3
"""Generate a native ACK infracfg compile-only probe, without registering hardware."""
import argparse
import hashlib
from pathlib import Path
import re

PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"

def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unexpected source revision")
    s = raw.decode()
    table, = re.findall(r'static const struct mtk_gate ifr_clks\[\] = \{(.*?)\n\};', s, re.S)
    table = re.sub(r'/\*.*?\*/', '', table, flags=re.S)
    pattern = r'GATE_IFR([0-5])\(\s*(CLK_IFR_\w+)\s*,\s*("[^"]+")\s*,\s*("[^"]+")\s*,\s*(\d+)\s*\)\s*,'
    entries = re.findall(pattern, table)
    if re.sub(pattern, '', table).strip() or len(entries) != 86:
        raise ValueError("unsupported gate table")
    if len({e[1] for e in entries}) != 86 or len({e[2] for e in entries}) != 86:
        raise ValueError("duplicate gate ID or name")
    lines = ["// SPDX-License-Identifier: GPL-2.0",
             "/* Derived from MediaTek Inc. 2019 MT6768 clock data. Compile probe only. */",
             "#include <linux/clk-provider.h>", "#include <linux/device.h>",
             "#include <linux/module.h>", "#include <linux/of.h>",
             '#include "clk-mtk.h"', '#include "clk-gate.h"',
             "#include <dt-bindings/clock/mt6768-clk.h>"]
    ops = ("no_setclr_inv", "no_setclr", "setclr", "setclr", "setclr", "setclr")
    for i, op in enumerate(ops):
        bank, = re.findall(r'static const struct mtk_gate_regs ifr' + str(i) + r'_cg_regs = \{.*?\n\};', s, re.S)
        macro, = re.findall(r'#define GATE_IFR' + str(i) + r'\(_id, _name, _parent, _shift\) \{.*?\n\s*\}', s, re.S)
        if f'.regs = &ifr{i}_cg_regs,' not in macro or f'.ops = &mtk_clk_gate_ops_{op},' not in macro:
            raise ValueError("unsupported original gate operation")
        lines.append(bank)
    lines.append("static const struct mtk_gate gates[] = {")
    for i, ident, name, parent, bit in entries:
        if not 0 <= int(bit) < 32:
            raise ValueError("invalid shift")
        lines.append(f"GATE_MTK_FLAGS({ident}, {name}, {parent}, &ifr{i}_cg_regs, {bit}, &mtk_clk_gate_ops_{ops[int(i)]}, CLK_OPS_PARENT_ENABLE),")
    lines.append("};")
    for _, ident, _, _, _ in entries:
        lines.append(f"static_assert({ident} >= 0 && {ident} < CLK_IFR_NR_CLK);")
    lines.extend(["static void __maybe_unused check_ids(int id) { switch (id) {"] +
                 [f"case {e[1]}:" for e in entries] + ["break; }}"])
    lines.append("""
static int __used a31_infracfg_register(struct device *dev,
                                      struct clk_hw_onecell_data **out)
{
    struct clk_hw_onecell_data *data;
    int ret;

    if (!dev || !dev->of_node || !out)
        return -EINVAL;
    *out = NULL;
    data = mtk_alloc_clk_data(CLK_IFR_NR_CLK);
    if (!data)
        return -ENOMEM;
    ret = mtk_clk_register_gates(dev, dev->of_node, gates, ARRAY_SIZE(gates), data);
    if (ret)
        goto free_data;
    ret = of_clk_add_hw_provider(dev->of_node, of_clk_hw_onecell_get, data);
    if (ret)
        goto unregister_gates;
    *out = data;
    return 0;
unregister_gates:
    mtk_clk_unregister_gates(gates, ARRAY_SIZE(gates), data);
free_data:
    mtk_free_clk_data(data);
    return ret;
}

static void __used a31_infracfg_unregister(struct device *dev,
                                          struct clk_hw_onecell_data *data)
{
    of_clk_del_provider(dev->of_node);
    mtk_clk_unregister_gates(gates, ARRAY_SIZE(gates), data);
    mtk_free_clk_data(data);
}
MODULE_LICENSE("GPL");
""")
    return "\n".join(lines)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.source.read_bytes()))

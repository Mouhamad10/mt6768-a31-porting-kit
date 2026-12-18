#!/usr/bin/env python3
"""Compile-only migration of ordinary pinned MT6768 muxes to ACK."""
import argparse
import hashlib
from pathlib import Path
import re

PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"

def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unexpected donor revision")
    s = re.sub(r'/\*.*?\*/|//[^\n]*', '', raw.decode(), flags=re.S)
    table, = re.findall(r'static const struct mtk_mux top_muxes\[\] = \{(.*?)\n\};', s, re.S)
    enabled, = re.findall(r'#else\s*(.*?)#endif', table, re.S)
    pattern = r'MUX_GATE_CLR_SET_UPD(_FLAGS)?\(([^()]*)\)\s*,'
    calls = re.findall(pattern, enabled)
    if len(calls) != 32 or re.sub(pattern, '', enabled).strip():
        raise ValueError("unsupported mux table")
    regs = dict(re.findall(r'(?m)^#define[ \t]+(CLK_CFG_\w+)[ \t]+(0x[0-9a-fA-F]+)[ \t]*$', s))
    parents = dict(re.findall(r'static const char \* const (\w+_parents)\[\] = \{([^{}]*)\};', s))
    selected, omitted = [], []
    for explicit, call in calls:
        args = [v.strip() for v in call.split(',')]
        if len(args) != (12 if explicit else 11):
            raise ValueError("unexpected argument count")
        flag = args.pop() if explicit else "0"
        ident, name, parent, reg, setreg, clrreg, shift, width, gate, updreg, upd = args
        if flag == "QUICK_SWITCH_CHK":
            omitted.append(ident)
            continue
        if flag not in ("0", "CLK_IS_CRITICAL"):
            raise ValueError("unsupported flag")
        if parent not in parents or not all(k in regs for k in (reg, setreg, clrreg, updreg)):
            raise ValueError("missing parent or register")
        wi, si, gi, ui = map(int, (width, shift, gate, upd))
        if not (1 <= wi <= 5 and 0 <= si < gi < 32 and si + wi <= gi and 0 <= ui < 32):
            raise ValueError("invalid mux bit field")
        names = re.findall(r'"[^"]+"', parents[parent])
        if not names or len(names) > (1 << wi) or re.sub(r'"[^"]+"|[\s,]', '', parents[parent]):
            raise ValueError("invalid parents")
        selected.append(args + [flag])
    if omitted != ["CLK_TOP_MM_SEL"] or len(selected) != 31:
        raise ValueError("unexpected omitted mux")
    if len({e[0] for e in selected}) != 31 or len({e[1] for e in selected}) != 31:
        raise ValueError("duplicate mux ID or name")
    lines = ["// SPDX-License-Identifier: GPL-2.0",
             "/* Derived from MediaTek Inc. 2019 MT6768 tables. Compile only. */",
             "/* MM mux intentionally omitted: QUICK_SWITCH_CHK is not ported. */",
             "#include <linux/clk-provider.h>", "#include <linux/device.h>",
             "#include <linux/module.h>", '#include "clk-mux.h"',
             "#include <dt-bindings/clock/mt6768-clk.h>"]
    for name in sorted({e[2] for e in selected}):
        lines.append(f"static const char * const {name}[] = {{{parents[name]}}};")
    for name in sorted({e[i] for e in selected for i in (3, 4, 5, 9)}):
        lines.append(f"#define {name} {regs[name]}")
    lines.append("static const struct mtk_mux muxes[] = {")
    lines += ["    MUX_GATE_CLR_SET_UPD_FLAGS(" + ", ".join(e) + ")," for e in selected]
    lines += ["};"]
    lines += [f"static_assert({e[0]} >= 0 && {e[0]} < CLK_TOP_NR_CLK);" for e in selected]
    lines += ["static void __maybe_unused check_ids(int id) { switch (id) {"] + [f"case {e[0]}:" for e in selected] + ["break; }}"]
    lines.append("""
static int __used a31_mux_register(struct device *dev, struct device_node *node,
                                  spinlock_t *lock, struct clk_hw_onecell_data *data)
{
    return mtk_clk_register_muxes(dev, muxes, ARRAY_SIZE(muxes), node, lock, data);
}

static void __used a31_mux_unregister(struct clk_hw_onecell_data *data)
{
    mtk_clk_unregister_muxes(muxes, ARRAY_SIZE(muxes), data);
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

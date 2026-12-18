#!/usr/bin/env python3
"""Native MT6768 MUX table candidate. Vendor quick-switch semantics stay blocked."""
import argparse
import hashlib
import json
import re
from pathlib import Path

PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"


def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unreviewed MT6768 clock source")
    s = re.sub(r'/\*.*?\*/|//[^\n]*', '', raw.decode(), flags=re.S)
    if not re.search(r'^#define MT_CCF_BRINGUP\s+0$', s, re.M):
        raise ValueError("unexpected bringup mode")
    table, = re.findall(r'static const struct mtk_mux top_muxes\[\]\s*=\s*\{\s*#if \(!MT_MUXPLL_ENABLE\).*?#else(.*?)#endif\s*\};', s, re.S)
    pattern = re.compile(r'(MUX_GATE_CLR_SET_UPD(?:_FLAGS)?)\s*\(([^()]*)\)\s*,?')
    rows = list(pattern.finditer(table))
    if len(rows) != 32 or pattern.sub('', table).strip():
        raise ValueError("unexpected mux inventory")
    parents = dict(re.findall(r'static const char \* const (\w+_parents)\[\]\s*=\s*(\{[^{}]*\});', s))
    regs = dict(re.findall(r'^#define (CLK_CFG_\w+)\s+(0x[0-9a-fA-F]+)\s*$', s, re.M))
    chunks = ['/* Native MT6768 mux compile-only subset. */',
              '#include <linux/clk-provider.h>', '#include <linux/kernel.h>',
              '#include "clk-mux.h"', '#include <dt-bindings/clock/mt6768-clk.h>']
    declarations = {}
    definitions = []
    blocked = []
    seen = set()
    for m in rows:
        args = [v.strip() for v in m[2].split(',')]
        explicit = m[1].endswith('_FLAGS')
        if len(args) != (12 if explicit else 11):
            raise ValueError("unexpected arguments")
        ident, name, parent, reg, setreg, clrreg, shift, width, gate, updreg, upd = args[:11]
        flags = args[11] if explicit else "0"
        if ident in seen:
            raise ValueError("duplicate " + ident)
        seen.add(ident)
        sh, w, g, u = map(int, (shift, width, gate, upd))
        if not (0 <= sh < 32 and 0 < w <= 8 and sh+w <= 32 and sh+w <= g < 32 and 0 <= u < 32):
            raise ValueError("invalid register field " + ident)
        if int(regs[setreg], 16) != int(regs[reg], 16)+4 or int(regs[clrreg], 16) != int(regs[reg], 16)+8:
            raise ValueError("unexpected register offsets")
        body = parents[parent]
        n = len(re.findall(r'"[^"]+"', body))
        if not 0 < n <= 1 << w:
            raise ValueError("invalid parent count " + ident)
        if flags == "QUICK_SWITCH_CHK":
            blocked.append({"id": ident, "reason": "vendor quick-switch flag has no reviewed native equivalent"})
            continue
        if flags not in ("0", "CLK_IS_CRITICAL"):
            raise ValueError("unknown mux flags " + flags)
        declarations[parent] = body
        args[3:6] = [regs[x] for x in (reg, setreg, clrreg)]
        args[9] = regs[updreg]
        # Native plain MUX macro adds CLK_SET_RATE_PARENT; donor does not.
        definitions.append(" MUX_GATE_CLR_SET_UPD_FLAGS(" + ", ".join(args[:11]+[flags]) + "),")
    if len(definitions) != 31 or len(blocked) != 1 or blocked[0]["id"] != "CLK_TOP_MM_SEL":
        raise ValueError("unexpected quick-switch exclusion")
    chunks += [f"static const char * const {name}[] = {body};" for name,body in declarations.items()]
    chunks += ["static const struct mtk_mux top_muxes[] = {", *definitions, "};",
               "static int __used a31_register_muxes(struct device *dev, struct device_node *node, spinlock_t *lock, struct clk_hw_onecell_data *data)",
               "{", " return mtk_clk_register_muxes(dev, top_muxes, ARRAY_SIZE(top_muxes), node, lock, data);", "}"]
    return "\n".join(chunks)+"\n", {"source_entries":32,"candidate_entries":31,"blocked":blocked,"provider_registered":False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source","output","report"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    code, report = generate(a.source.read_bytes())
    a.output.write_text(code)
    a.report.write_text(json.dumps(report,indent=2)+"\n")


if __name__ == "__main__":
    main()

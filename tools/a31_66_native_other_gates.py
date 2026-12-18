#!/usr/bin/env python3
"""Translate pinned MT6768 gate tables to native ACK, compile-only."""
import argparse
import hashlib
from pathlib import Path
import re

PIN = '39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb'
COUNTS = dict(top=14, peri=1, venc=3, vdec=4, cam=9, img=5, audio=12, mm=32,
              mipi0a=1, mipi0b=1, mipi1a=1, mipi1b=1, mipi2a=1, mipi2b=1,
              mfgcfg=1, gce=1, apmixed=10)
OPS = {'mtk_clk_gate_ops_' + suffix for suffix in
       ('setclr', 'setclr_inv', 'no_setclr', 'no_setclr_inv')}
ENTRY = re.compile(r'(GATE_\w+)\(\s*(CLK_\w+)\s*,\s*("[^"]+")\s*,\s*("[^"]+")\s*,\s*(\d+)\s*\)\s*,')


def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('unexpected donor source')
    source = re.sub(r'/\*.*?\*/|//[^\n]*', '', raw.decode(), flags=re.S)
    source = source.replace('\\\n', ' ')
    lines = ['// SPDX-License-Identifier: GPL-2.0',
             '/* Derived from MediaTek Inc. 2019 MT6768 clock data. Compile only. */',
             '#include <linux/clk-provider.h>', '#include <linux/device.h>',
             '#include <linux/module.h>', '#include "clk-gate.h"',
             '#include <dt-bindings/clock/mt6768-clk.h>']
    emitted = set()
    for provider, count in COUNTS.items():
        body, = re.findall(r'static const struct mtk_gate ' + provider + r'_clks\[\] = \{(.*?)\n\};', source, re.S)
        entries = ENTRY.findall(body)
        if len(entries) != count or ENTRY.sub('', body).strip():
            raise ValueError('unsupported table: ' + provider)
        if len({e[1] for e in entries}) != count or len({e[2] for e in entries}) != count:
            raise ValueError('duplicate symbolic ID or name: ' + provider)
        rows = []
        for macro, ident, name, parent, bit in entries:
            definition, = re.findall(r'#define ' + macro + r'\(_id, _name, _parent, _shift\)\s*\{([^{}]*)\}', source)
            fields = dict(re.findall(r'\.(\w+)\s*=\s*([^,]+),', definition))
            if set(fields) != {'id', 'name', 'parent_name', 'regs', 'shift', 'ops'}:
                raise ValueError('unexpected gate fields: ' + macro)
            if any(fields[k].strip() != v for k, v in [('id','_id'),('name','_name'),('parent_name','_parent'),('shift','_shift')]):
                raise ValueError('unexpected macro semantics: ' + macro)
            bank, op = fields['regs'].strip(), fields['ops'].strip()
            if not re.fullmatch(r'&\w+_cg_regs', bank) or op[1:] not in OPS or not op.startswith('&'):
                raise ValueError('unsupported gate operation: ' + macro)
            if not 0 <= int(bit) < 32:
                raise ValueError('invalid shift')
            bank = bank[1:]
            if bank not in emitted:
                reg, = re.findall(r'static const struct mtk_gate_regs ' + bank + r' = \{[^{}]*\};', source)
                lines.append(reg)
                emitted.add(bank)
            rows.append(f'GATE_MTK_FLAGS({ident}, {name}, {parent}, &{bank}, {bit}, {op}, CLK_OPS_PARENT_ENABLE),')
        lines += [f'static const struct mtk_gate {provider}_gates[] = {{'] + rows + ['};']
        limit = 'CLK_' + provider.upper() + '_NR_CLK'
        lines += [f'static_assert({e[1]} >= 0 && {e[1]} < {limit});' for e in entries]
        lines += [f'static void __maybe_unused check_{provider}_ids(int id) {{ switch (id) {{'] + [f'case {e[1]}:' for e in entries] + ['break; }}']
        lines += [f'static int __used register_{provider}(struct device *dev, struct device_node *node, struct clk_hw_onecell_data *data)',
                  '{', f'    return mtk_clk_register_gates(dev, node, {provider}_gates, ARRAY_SIZE({provider}_gates), data);', '}',
                  f'static void __used unregister_{provider}(struct clk_hw_onecell_data *data)',
                  '{', f'    mtk_clk_unregister_gates({provider}_gates, ARRAY_SIZE({provider}_gates), data);', '}']
    return '\n'.join(lines + ['MODULE_LICENSE("GPL");', ''])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.source.read_bytes()))

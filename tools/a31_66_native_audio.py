#!/usr/bin/env python3
"""Stage MT6768 audio composite clock tables against native ACK APIs."""
import argparse
import hashlib
from pathlib import Path
import re

PIN = '39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb'


def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('unexpected donor revision')
    source = re.sub(r'/\*.*?\*/|//[^\n]*', '', raw.decode(), flags=re.S)
    table, = re.findall(r'static const struct mtk_composite top_audmuxes\[\] = \{(.*?)\n\};', source, re.S)
    pattern = r'(MUX|DIV_GATE)\(([^()]*)\)\s*,'
    rows = [(kind, [x.strip() for x in args.split(',')]) for kind, args in re.findall(pattern, table)]
    if re.sub(pattern, '', table).strip() or [k for k, _ in rows] != ['MUX'] * 4 + ['DIV_GATE'] * 4:
        raise ValueError('unsupported audio composite table')
    ids = [a[0] for _, a in rows]
    names = [a[1] for _, a in rows]
    if len(set(ids)) != 8 or len(set(names)) != 8:
        raise ValueError('duplicate audio composite ID or name')
    lines = ['// SPDX-License-Identifier: GPL-2.0',
             '/* Derived from MediaTek Inc. 2019 MT6768 clock data. Compile only. */',
             '#include <linux/clk-provider.h>', '#include <linux/device.h>',
             '#include <linux/err.h>', '#include <linux/module.h>',
             '#include "clk-mtk.h"', '#include <dt-bindings/clock/mt6768-clk.h>']
    for i, (kind, a) in enumerate(rows):
        if kind == 'MUX':
            if len(a) != 6 or a[3:] != ['0x320', str(8 + i), '1']:
                raise ValueError('unexpected mux geometry')
            parent, = re.findall(r'static const char \* const ' + re.escape(a[2]) + r'\[\] = \{[^{}]*\};', source)
            if re.findall(r'"[^"]+"', parent) != ['"aud_1_sel"']:
                raise ValueError('unexpected mux parent')
            lines.append(parent)
        else:
            j = i - 4
            if len(a) != 8 or a[2] != rows[j][1][1] or a[3:] != ['0x320', str(2+j), '0x324', '8', str(8*j)]:
                raise ValueError('unexpected divider/gate geometry')
    lines += ['static const struct mtk_composite clocks[] = {'] + [k + '(' + ', '.join(a) + '),' for k, a in rows] + ['};']
    lines += [f'static_assert({i} >= 0 && {i} < CLK_TOP_NR_CLK);' for i in ids]
    lines += ['static void __maybe_unused check_ids(int id) { switch (id) {'] + [f'case {i}:' for i in ids] + ['break; }}']
    lines.append('''
/* Native bulk rollback checks mcs->id instead of mc->id. Register one
 * at a time, after verifying all destination slots are unoccupied.
 */
static int __used a31_audio_register(struct device *dev, void __iomem *base,
                                    spinlock_t *lock, struct clk_hw_onecell_data *data)
{
    int i, ret;

    if (!dev || !base || !data || data->num != CLK_TOP_NR_CLK)
        return -EINVAL;
    for (i = 0; i < ARRAY_SIZE(clocks); i++)
        if (!IS_ERR_OR_NULL(data->hws[clocks[i].id]))
            return -EEXIST;
    for (i = 0; i < ARRAY_SIZE(clocks); i++) {
        ret = mtk_clk_register_composites(dev, &clocks[i], 1, base, lock, data);
        if (ret) {
            mtk_clk_unregister_composites(clocks, i, data);
            return ret;
        }
    }
    return 0;
}

static void __used a31_audio_unregister(struct clk_hw_onecell_data *data)
{
    mtk_clk_unregister_composites(clocks, ARRAY_SIZE(clocks), data);
}
MODULE_LICENSE("GPL");
''')
    return '\n'.join(lines)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.source.read_bytes()))

#!/usr/bin/env python3
"""Compile-only APMIXED lifecycle fixture; no hardware initialization."""
import argparse
from pathlib import Path
import re


def generate(directory):
    pll = (directory / 'a31-pll.c').read_text()
    gates = (directory / 'a31-other-gates.c').read_text()
    table, = re.findall(r'static const struct mtk_gate apmixed_gates\[\] = \{[^{}]*\};', gates)
    bank, = re.findall(r'static const struct mtk_gate_regs apmixed_cg_regs = \{[^{}]*\};', gates)
    pll_ids = re.findall(r'^\s*PLL\((CLK_APMIXED_\w+),', pll, re.M)
    gate_ids = re.findall(r'^\s*GATE_MTK_FLAGS\((CLK_APMIXED_\w+),', table, re.M)
    ids = pll_ids + gate_ids
    if len(pll_ids) != 10 or len(gate_ids) != 10 or len(set(ids)) != 20:
        raise ValueError('unexpected APMIXED slot coverage')
    lines = [pll.replace('MODULE_LICENSE("GPL");', ''),
             '#include <linux/device.h>', '#include <linux/err.h>',
             '#include <linux/of.h>', '#include "clk-gate.h"', '#include "clk-mtk.h"', bank, table]
    lines += [f'static_assert({i} >= 0 && {i} < CLK_APMIXED_NR_CLK);' for i in ids]
    lines += ['static void __maybe_unused check_all_apmixed_slots(int id) { switch (id) {'] + [f'case {i}:' for i in ids] + ['break; }}']
    lines.append('''
static void __used a31_apmixed_fixture_cleanup(struct clk_hw_onecell_data *data)
{
    mtk_clk_unregister_gates(apmixed_gates, ARRAY_SIZE(apmixed_gates), data);
    a31_plls_unregister(data);
    mtk_free_clk_data(data);
}

/* No provider publication, register writes or platform-driver binding. */
static int __used a31_apmixed_fixture_prepare(struct device *dev,
                                              struct clk_hw_onecell_data **out)
{
    struct clk_hw_onecell_data *data;
    unsigned int i;
    int ret;

    if (!dev || !dev->of_node || !out)
        return -EINVAL;
    *out = NULL;
    data = mtk_alloc_clk_data(CLK_APMIXED_NR_CLK);
    if (!data)
        return -ENOMEM;
    ret = a31_plls_register(dev->of_node, data);
    if (ret)
        goto free_data;
    for (i = 0; i < ARRAY_SIZE(plls); i++) {
        if (IS_ERR_OR_NULL(data->hws[plls[i].id])) {
            ret = -EINVAL;
            goto undo_plls;
        }
    }
    ret = mtk_clk_register_gates(dev, dev->of_node, apmixed_gates,
                                 ARRAY_SIZE(apmixed_gates), data);
    if (ret)
        goto undo_plls;
    for (i = 0; i < ARRAY_SIZE(apmixed_gates); i++) {
        if (IS_ERR_OR_NULL(data->hws[apmixed_gates[i].id])) {
            ret = -EINVAL;
            goto undo_gates;
        }
    }
    *out = data;
    return 0;
undo_gates:
    mtk_clk_unregister_gates(apmixed_gates, ARRAY_SIZE(apmixed_gates), data);
undo_plls:
    a31_plls_unregister(data);
free_data:
    mtk_free_clk_data(data);
    return ret;
}
MODULE_LICENSE("GPL");
''')
    result = '\n'.join(lines)
    if re.search(r'\b(?:of_clk_add_hw_provider|platform_driver_register|module_init|module_exit|writel|regmap_write)\s*\(', result):
        raise ValueError('unexpected activation or direct write')
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.directory))

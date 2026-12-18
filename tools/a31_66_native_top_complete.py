#!/usr/bin/env python3
"""Compose all 131 TOPCKGEN clocks into one non-publishing CCF fixture."""
import argparse
from pathlib import Path
import re


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError('missing or ambiguous anchor: ' + old)
    return source.replace(old, new)


def generate(directory):
    top = (directory / 'a31-top-transaction.c').read_text()
    mm = (directory / 'a31-mm-switch.c').read_text()
    match, = re.findall(r'static const unsigned int top_fixture_ids\[\] = \{(.*?)\n\};', top, re.S)
    ids = re.findall(r'^\s*(CLK_TOP_\w+),$', match, re.M)
    if len(ids) != 130 or len(set(ids)) != 130 or 'CLK_TOP_MM_SEL' in ids:
        raise ValueError('unexpected TOPCKGEN scope')
    if top.count('case CLK_TOP_MM_SEL:') != 1:
        raise ValueError('missing cross-table numeric check')
    for symbol in ('a31_mm_ccf_register_fixture', 'a31_mm_ccf_unregister_fixture'):
        if mm.count(symbol + '(') != 1:
            raise ValueError('unexpected MM lifecycle: ' + symbol)
    top = replace_once(top, 'static const unsigned int top_fixture_ids[] = {',
                       'static const unsigned int top_fixture_ids[] = {\nCLK_TOP_MM_SEL,')
    top = replace_once(top, 'a31_top_fixture_cleanup(struct clk_hw_onecell_data *data)',
                       'a31_top_complete_cleanup(struct clk_hw_onecell_data *data, struct a31_mm_ccf *mm)')
    top = replace_once(top, '    a31_mux_unregister(data);\n    a31_top_fixed_unregister(data);',
                       '    a31_mux_unregister(data);\n    a31_mm_ccf_unregister_fixture(mm);\n    data->hws[CLK_TOP_MM_SEL] = ERR_PTR(-ENOENT);\n    a31_top_fixed_unregister(data);')
    top = replace_once(top, 'a31_top_fixture_prepare(struct device *dev, void __iomem *base,',
                       'a31_top_complete_prepare(struct device *dev, void __iomem *base,\n                                          struct a31_mm_ccf *mm,')
    top = replace_once(top, '    *out = NULL;\n    data = mtk_alloc_clk_data(CLK_TOP_NR_CLK);', '''    *out = NULL;
    if (!mm || !mm->snapshot || mm->lock != lock || IS_ERR_OR_NULL(mm->map))
        return -EINVAL;
    if (mm->map != device_node_to_regmap(dev->of_node))
        return -EINVAL;
    data = mtk_alloc_clk_data(CLK_TOP_NR_CLK);''')
    top = replace_once(top, '''    ret = a31_mux_register(dev, dev->of_node, lock, data);
    if (ret)
        goto undo_fixed;''', '''    if (!IS_ERR_OR_NULL(data->hws[CLK_TOP_MM_SEL])) {
        ret = -EEXIST;
        goto undo_fixed;
    }
    ret = a31_mm_ccf_register_fixture(dev, mm);
    if (ret)
        goto undo_fixed;
    data->hws[CLK_TOP_MM_SEL] = &mm->hw;
    ret = a31_mux_register(dev, dev->of_node, lock, data);
    if (ret)
        goto undo_mm;''')
    top = replace_once(top, 'undo_fixed:\n    a31_top_fixed_unregister(data);', '''undo_mm:
    a31_mm_ccf_unregister_fixture(mm);
    data->hws[CLK_TOP_MM_SEL] = ERR_PTR(-ENOENT);
undo_fixed:
    a31_top_fixed_unregister(data);''')
    top = replace_once(top, '/* Deliberately never publish a partial provider to Device Tree. */',
                       '/* All 131 declared slots checked; still no OF publication. */')
    mm = replace_once(mm, 'MODULE_LICENSE("GPL");', '')
    result = mm + '\n#include <linux/mfd/syscon.h>\n' + top
    if re.search(r'\b(?:of_clk_add_hw_provider|platform_driver_register|module_init|module_exit)\s*\(', result):
        raise ValueError('unexpected provider activation')
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    args.output.write_text(generate(args.directory))

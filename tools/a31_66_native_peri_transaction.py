#!/usr/bin/env python3
"""Generate the PERICFG native lifecycle without enabling board initialization."""
import argparse
import hashlib
from pathlib import Path
import re

PIN = '39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb'


def generate(raw, gates):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('unexpected donor revision')
    source = raw.decode()
    body, = re.findall(r'static int mtk_pericfg_init\(struct platform_device \*pdev\)\s*\{(.*?)\n\}', source, re.S)
    for token in ('mtk_alloc_clk_data(CLK_PERI_NR_CLK)', 'mtk_clk_register_gates(node, peri_clks,',
                  'clk_writel(PERIAXI_SI0_CTL, clk_readl(PERIAXI_SI0_CTL) & ~PERI_CG);'):
        if token not in body:
            raise ValueError('unexpected PERICFG source lifecycle')
    if not re.search(r'\.compatible\s*=\s*"mediatek,pericfg"\s*,\s*\.data\s*=\s*mtk_pericfg_init\s*,', source):
        raise ValueError('unexpected OF match')
    table, = re.findall(r'static const struct mtk_gate peri_gates\[\] = \{[^{}]*\};', gates)
    bank, = re.findall(r'static const struct mtk_gate_regs peri_cg_regs = \{[^{}]*\};', gates)
    expected = 'GATE_MTK_FLAGS(CLK_PERIAXI_DISABLE, "periaxi_disable", "axi_ck", &peri_cg_regs, 31, &mtk_clk_gate_ops_no_setclr_inv, CLK_OPS_PARENT_ENABLE),'
    if table.splitlines()[1:-1] != [expected]:
        raise ValueError('unexpected PERICFG gate table')
    if dict(re.findall(r'\.(set_ofs|clr_ofs|sta_ofs)\s*=\s*(0x[0-9a-fA-F]+),', bank)) != dict.fromkeys(('set_ofs','clr_ofs','sta_ofs'), '0x20C'):
        raise ValueError('unexpected PERICFG register bank')
    lines = ['// SPDX-License-Identifier: GPL-2.0',
             '/* Derived from MediaTek Inc. 2019 MT6768 clock data. Compile only. */',
             '#include <linux/clk-provider.h>', '#include <linux/device.h>',
             '#include <linux/err.h>', '#include <linux/module.h>', '#include <linux/of.h>',
             '#include "clk-mtk.h"', '#include "clk-gate.h"',
             '#include <dt-bindings/clock/mt6768-clk.h>', bank, table]
    lines.append('''
static_assert(CLK_PERIAXI_DISABLE >= 0 && CLK_PERIAXI_DISABLE < CLK_PERI_NR_CLK);

/* The donor also initializes the PERIAXI_SI0_CTL register. That board-specific
 * operation is intentionally excluded until early-boot sequencing is verified.
 * This fixture cannot be bound or publish an OF provider.
 */
static int __used a31_peri_fixture_prepare(struct device *dev,
                                          struct clk_hw_onecell_data **out)
{
    struct clk_hw_onecell_data *data;
    int ret;

    if (!dev || !dev->of_node || !out)
        return -EINVAL;
    *out = NULL;
    if (!of_device_is_compatible(dev->of_node, "mediatek,pericfg"))
        return -ENODEV;
    data = mtk_alloc_clk_data(CLK_PERI_NR_CLK);
    if (!data)
        return -ENOMEM;
    ret = mtk_clk_register_gates(dev, dev->of_node, peri_gates,
                                 ARRAY_SIZE(peri_gates), data);
    if (ret)
        goto free_data;
    if (IS_ERR_OR_NULL(data->hws[CLK_PERIAXI_DISABLE])) {
        ret = -EINVAL;
        mtk_clk_unregister_gates(peri_gates, ARRAY_SIZE(peri_gates), data);
        goto free_data;
    }
    *out = data;
    return 0;
free_data:
    mtk_free_clk_data(data);
    return ret;
}

static void __used a31_peri_fixture_cleanup(struct clk_hw_onecell_data *data)
{
    mtk_clk_unregister_gates(peri_gates, ARRAY_SIZE(peri_gates), data);
    mtk_free_clk_data(data);
}
MODULE_LICENSE("GPL");
''')
    result = '\n'.join(lines)
    if re.search(r'\b(?:of_clk_add_hw_provider|platform_driver_register|module_init|module_exit|writel|regmap_write)\s*\(', result):
        raise ValueError('unexpected activation or direct write')
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('gates', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.source.read_bytes(), a.gates.read_text()))

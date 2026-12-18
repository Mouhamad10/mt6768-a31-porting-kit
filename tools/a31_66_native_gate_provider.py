#!/usr/bin/env python3
"""Generate native provider lifecycle code for 14 gate-only clock domains.

Compile fixture only: no module init, driver registration, or hardware access.
PERI, TOP and APMIXED require separate device-specific initialization.
"""
import argparse
from pathlib import Path
import re
from a31_66_native_other_gates import generate as generate_gates

DOMAINS = {
    'audio': ('mediatek,audio', 'mtk_audio_init'),
    'cam': ('mediatek,mt6768-camsys', 'mtk_camsys_init'),
    'img': ('mediatek,mt6768-imgsys', 'mtk_imgsys_init'),
    'gce': ('mediatek,mt6768-gceclk', 'mtk_gce_init'),
    'mm': ('mediatek,mmsys_config', 'mtk_mmsys_config_init'),
    'mfgcfg': ('mediatek,mfgcfg', 'mtk_mfgcfg_init'),
    'venc': ('mediatek,venc_gcon', 'mtk_venc_global_con_init'),
    'vdec': ('mediatek,vdec_gcon', 'mtk_vdec_global_con_init'),
    **{f'mipi{i}{j}': (f'mediatek,mipi_rx_ana_csi{i}{j}', f'mtk_mipi{i}{j}_init')
       for i in range(3) for j in 'ab'},
}


def generate(raw):
    base = generate_gates(raw)
    source = raw.decode()
    lines = ['#include <linux/err.h>', '#include <linux/of_device.h>',
             '#include <linux/platform_device.h>', '#include "clk-mtk.h"',
             'struct a31_gate_domain {', '    const struct mtk_gate *gates;',
             '    unsigned int count;', '    unsigned int slots;', '};']
    for domain, (compatible, init) in DOMAINS.items():
        match = r'\.compatible\s*=\s*"' + re.escape(compatible) + r'"\s*,\s*\.data\s*=\s*' + init + r'\s*,'
        if len(re.findall(match, source)) != 1:
            raise ValueError('unexpected OF match: ' + domain)
        body, = re.findall(r'static int\s+' + init + r'\(struct platform_device \*pdev\)\s*\{(.*?)\n\}', source, re.S)
        limit = 'CLK_' + domain.upper() + '_NR_CLK'
        if f'mtk_alloc_clk_data({limit})' not in body or not re.search(r'mtk_clk_register_gates\(node,\s*' + domain + r'_clks,\s*ARRAY_SIZE\(' + domain + r'_clks\)', body):
            raise ValueError('unexpected source allocation or table: ' + domain)
        lines += [f'static const struct a31_gate_domain domain_{domain} = {{',
                  f'    .gates = {domain}_gates,', f'    .count = ARRAY_SIZE({domain}_gates),',
                  f'    .slots = {limit},', '};']
    lines += ['static const struct of_device_id gate_domains[] = {']
    lines += [f'    {{ .compatible = "{c}", .data = &domain_{d} }},' for d, (c, _) in DOMAINS.items()]
    lines += ['    { }', '};']
    lines.append('''
static int __used a31_gate_provider_probe(struct platform_device *pdev)
{
    const struct of_device_id *match;
    const struct a31_gate_domain *d;
    struct clk_hw_onecell_data *data;
    struct device *dev = &pdev->dev;
    int ret;
    unsigned int i;

    if (!dev->of_node)
        return -ENODEV;
    match = of_match_node(gate_domains, dev->of_node);
    if (!match || !match->data)
        return -ENODEV;
    if (platform_get_drvdata(pdev))
        return -EBUSY;
    d = match->data;
    data = mtk_alloc_clk_data(d->slots);
    if (!data)
        return -ENOMEM;
    ret = mtk_clk_register_gates(dev, dev->of_node, d->gates, d->count, data);
    if (ret)
        goto free_data;
    for (i = 0; i < d->count; i++) {
        if (IS_ERR_OR_NULL(data->hws[d->gates[i].id])) {
            ret = -EINVAL;
            goto unregister_gates;
        }
    }
    ret = of_clk_add_hw_provider(dev->of_node, of_clk_hw_onecell_get, data);
    if (ret)
        goto unregister_gates;
    platform_set_drvdata(pdev, data);
    return 0;
unregister_gates:
    mtk_clk_unregister_gates(d->gates, d->count, data);
free_data:
    mtk_free_clk_data(data);
    return ret;
}

static void __used a31_gate_provider_remove(struct platform_device *pdev)
{
    const struct of_device_id *match = of_match_node(gate_domains, pdev->dev.of_node);
    struct clk_hw_onecell_data *data = platform_get_drvdata(pdev);
    const struct a31_gate_domain *d;

    if (!match || !match->data || !data)
        return;
    d = match->data;
    of_clk_del_provider(pdev->dev.of_node);
    platform_set_drvdata(pdev, NULL);
    mtk_clk_unregister_gates(d->gates, d->count, data);
    mtk_free_clk_data(data);
}
''')
    return base + '\n' + '\n'.join(lines)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.source.read_bytes()))

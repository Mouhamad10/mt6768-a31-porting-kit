#!/usr/bin/env python3
"""Combine TOPCKGEN native fragments and exercise transactional registration.

The multimedia mux is still absent. This fixture must not publish an OF
provider, register a platform driver or be included in a boot module.
"""
import argparse
from pathlib import Path
import re

PARTS = {"a31-top-fixed": 77, "a31-top-mux": 31,
         "a31-audio": 8, "a31-other-gates": 14}
ROW = re.compile(r'^\s*(?:FIXED_CLK|FACTOR_FLAGS|MUX_GATE_CLR_SET_UPD_FLAGS|MUX|DIV_GATE|GATE_MTK_FLAGS)\((CLK_TOP_\w+),\s*"([^"]+)"', re.M)


def generate(directory):
    chunks, ids, names = [], [], []
    for name, expected in PARTS.items():
        s = (directory / (name + ".c")).read_text()
        rows = ROW.findall(s)
        if len(rows) != expected:
            raise ValueError("unexpected TOPCKGEN entry count: " + name)
        for ident, clock in rows:
            if ident in ids or clock in names:
                raise ValueError("duplicate TOPCKGEN ID or name")
            ids.append(ident)
            names.append(clock)
        s = s.replace("check_ids(", name.replace("-", "_") + "_check_ids(")
        s = s.replace('MODULE_LICENSE("GPL");', '')
        chunks.append(s)
    if "CLK_TOP_MM_SEL" in ids or len(ids) != 130:
        raise ValueError("unexpected incomplete-provider scope")
    chunks += ["#include <linux/err.h>", "#include <linux/of.h>",
               "static void __maybe_unused check_all_top_slots(int id) { switch (id) {"]
    # Numeric duplicate detection spans ALL constituent tables, not just each
    # table alone. Include the missing mux ID to prevent a conflicting port.
    chunks += ["case " + i + ":" for i in ids + ["CLK_TOP_MM_SEL"]]
    chunks += ["break; }}", "static const unsigned int top_fixture_ids[] = {"]
    chunks += [i + "," for i in ids]
    chunks += ["};"]
    chunks.append("""
static void __used a31_top_fixture_cleanup(struct clk_hw_onecell_data *data)
{
    a31_audio_unregister(data);
    unregister_top(data);
    a31_mux_unregister(data);
    a31_top_fixed_unregister(data);
    mtk_free_clk_data(data);
}

/* Offline compile fixture. No caller, OF publication or hardware enable. */
static int __used a31_top_fixture_prepare(struct device *dev, void __iomem *base,
                                          spinlock_t *lock,
                                          struct clk_hw_onecell_data **out)
{
    struct clk_hw_onecell_data *data;
    unsigned int i;
    int ret;

    if (!dev || !dev->of_node || !base || !lock || !out)
        return -EINVAL;
    *out = NULL;
    data = mtk_alloc_clk_data(CLK_TOP_NR_CLK);
    if (!data)
        return -ENOMEM;
    ret = a31_top_fixed_register(data);
    if (ret)
        goto free_data;
    ret = a31_mux_register(dev, dev->of_node, lock, data);
    if (ret)
        goto undo_fixed;
    ret = register_top(dev, dev->of_node, data);
    if (ret)
        goto undo_mux;
    ret = a31_audio_register(dev, base, lock, data);
    if (ret)
        goto undo_gates;
    for (i = 0; i < ARRAY_SIZE(top_fixture_ids); i++) {
        if (IS_ERR_OR_NULL(data->hws[top_fixture_ids[i]])) {
            ret = -EINVAL;
            goto undo_audio;
        }
    }
    /* Deliberately never publish a partial provider to Device Tree. */
    *out = data;
    return 0;

undo_audio:
    a31_audio_unregister(data);
undo_gates:
    unregister_top(data);
undo_mux:
    a31_mux_unregister(data);
undo_fixed:
    a31_top_fixed_unregister(data);
free_data:
    mtk_free_clk_data(data);
    return ret;
}
MODULE_LICENSE("GPL");
""")
    result = "\n".join(chunks)
    if re.search(r'\b(?:of_clk_add_hw_provider|platform_driver_register|module_init|module_exit)\s*\(', result):
        raise ValueError("unexpected provider activation")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.directory))

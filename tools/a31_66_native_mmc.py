#!/usr/bin/env python3
"""Stage the native ACK MMC host with the reviewed MT6768 match data.

This is a compile-only candidate. Do not add to the release image until
clock, pinctrl, regulator, reset and storage/runtime contracts are verified.
"""
import argparse
import hashlib
import re
from pathlib import Path

PINS = (
    "38134716aa1b186f6435b57a03154f5a534e500c7397f375a011b924a55d276c",
    "b6649aea1555b4e405098fb05e9b398173475550b6af1f6d968236a7dda4d94e",
    "055b39abaf474496866488409546947d0a1d35a7cac95261c10900ce8a7ad482",
)


def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("unexpected anchor: " + old[:80])
    return s.replace(old, new, 1)


def generate(native, donor, header):
    for raw, pin in zip((native, donor, header), PINS):
        if hashlib.sha256(raw).hexdigest() != pin:
            raise ValueError("unreviewed MMC source")
    n, d, hdr = (x.decode() for x in (native, donor, header))
    entry, = re.findall(r'static const struct mtk_mmc_compatible mt6768_compat = \{(.*?)\n\};', d, re.S)
    reference, = re.findall(r'static const struct mtk_mmc_compatible mt8183_compat = \{(.*?)\n\};', n, re.S)
    common = dict(re.findall(r'\.(\w+)\s*=\s*([^,\n{}]+),', reference))
    candidate = dict(re.findall(r'\.(\w+)\s*=\s*([^,\n{}]+),', entry))
    for key, value in common.items():
        if key != "stop_clk_fix" and candidate.get(key) != value:
            raise ValueError("MT6768 differs from native reference: " + key)
    if common.get("stop_clk_fix") != "true":
        raise ValueError("native stop delay support missing")
    for key, val in {"stop_cnt": "3", "pop_cnt": "8", "need_gate_cg": "true",
                     "set_type": "MSDC_CLK_SET_V1", "new_tx_ver": "0",
                     "new_rx_ver": "0"}.items():
        if candidate.get(key) != val:
            raise ValueError("unexpected MT6768 setting: " + key)
    if not re.search(r'\.stop_clk_set\s*=\s*\{\s*\.enable\s*=\s*1,', entry):
        raise ValueError("stop clock settings absent")
    if not re.search(r'\.infra_check\s*=\s*\{\s*\.enable\s*=\s*false,', entry):
        raise ValueError("unexpected infrastructure check")
    for key, value in (("MSDC_PATCH_BIT1", "0xb4"), ("MSDC_PATCH_BIT2", "0xb8")):
        for source in (n, hdr):
            if not re.search(r'^#define\s+' + key + r'\s+' + value + r'\s*$', source, re.M):
                raise ValueError("register offset mismatch: " + key)
    if not re.search(r'^#define\s+MSDC_PB2_POP_EN_CNT\s+\(0xf << 20\)', hdr, re.M):
        raise ValueError("unreviewed POP field")
    if "MSDC_PB2_POP_EN_CNT" in n:
        raise ValueError("native POP field already exists")
    n = once(n, "static const struct of_device_id msdc_of_ids[] = {",
             "/* A31 MT6768: reviewed native data plus board-specific POP delay. */\n"
             "static const struct mtk_mmc_compatible mt6768_compat = {" + reference +
             "\n\t.a31_pop_count = 8,\n};\n\n"
             "static const struct of_device_id msdc_of_ids[] = {")
    n = once(n, "\tbool stop_clk_fix;", "\tbool stop_clk_fix;\n\tu8 a31_pop_count;")
    n = once(n, '\t{ .compatible = "mediatek,mt6779-mmc", .data = &mt6779_compat},',
             '\t{ .compatible = "mediatek,mt6779-mmc", .data = &mt6779_compat},\n'
             '\t{ .compatible = "mediatek,mt6768-mmc", .data = &mt6768_compat},')
    anchor = re.search(r'^#define MSDC_PB2_SUPPORT_64G[^\n]*$', n, re.M).group()
    n = once(n, anchor, anchor + "\n#define MSDC_PB2_POP_EN_CNT      GENMASK(23, 20)")
    n = once(n, "\t\t\t      MSDC_PATCH_BIT1_STOP_DLY, 3);",
             "\t\t\t      MSDC_PATCH_BIT1_STOP_DLY, 3);\n"
             "\t\tif (host->dev_comp->a31_pop_count)\n"
             "\t\t\tsdr_set_field(host->base + MSDC_PATCH_BIT2,\n"
             "\t\t\t\t      MSDC_PB2_POP_EN_CNT,\n"
             "\t\t\t\t      host->dev_comp->a31_pop_count);")
    return n


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "donor", "header", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.native.read_bytes(), a.donor.read_bytes(),
                                 a.header.read_bytes()))

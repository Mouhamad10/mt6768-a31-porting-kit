#!/usr/bin/env python3
"""Compile a bootloader-state-preserving MM mux candidate.

This deliberately does NOT port dynamic MM DVFS or its RDMA polling workaround.
A read-only mux is useful for diagnostic bring-up while the display is not
being driven. It must not be represented as full multimedia clock support.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from a31_66_native_clock_pll import PIN, STOCK_BLOB
from a31_66_storage_clock_closure import REVISED_PIN


def parse_mm(source, donor):
    source = re.sub(r'/\*.*?\*/|//[^\n]*', '', source, flags=re.S)
    parents, = re.findall(r'static const char \* const mm_parents\[\]\s*(?:__initconst\s*)?=\s*\{([^{}]*)\};', source)
    names = re.findall(r'"([^"]+)"', parents)
    macro = "MUX_GATE_CLR_SET_UPD_FLAGS" if donor else "MUX_CLR_SET_UPD"
    rows = re.findall(r'\b' + macro + r'\(\s*CLK_TOP_MM_SEL,\s*([^()]*)\)', source)
    expected = ['"mm_sel"', 'mm_parents', 'CLK_CFG_0', 'CLK_CFG_0_SET',
                'CLK_CFG_0_CLR', '16', '3', '23', 'CLK_CFG_UPDATE', '2']
    if donor:
        expected.append('QUICK_SWITCH_CHK')
    if sum([x.strip() for x in row.split(',')] == expected for row in rows) != 1:
        raise ValueError("unreviewed active MM mux row")
    regs = dict(re.findall(r'(?m)^#define\s+(CLK_CFG_\w+)\s+(0x[0-9a-fA-F]+)\s*$',source))
    if [int(regs[k],16) for k in expected[2:5]+[expected[8]]] != [0x40,0x44,0x48,0x4]:
        raise ValueError("unreviewed MM mux offsets")
    if len(names) != 8 or len(set(names)) != 8:
        raise ValueError("unreviewed MM mux parent count")
    return names


def generate(donor, stock, candidate):
    if hashlib.sha256(donor).hexdigest() != PIN or hashlib.sha256(candidate).hexdigest() != REVISED_PIN:
        raise ValueError("unreviewed input")
    if hashlib.sha1(b"blob " + str(len(stock)).encode() + b"\0" + stock).hexdigest() != STOCK_BLOB:
        raise ValueError("unreviewed stock")
    parents = parse_mm(donor.decode(), True)
    if parents != parse_mm(stock.decode(), False):
        raise ValueError("MM parents changed")
    s = candidate.decode()
    anchor = "static const struct mtk_mux top_muxes[] = {\n"
    if s.count(anchor) != 1 or "CLK_TOP_MM_SEL," in s or "mm_parents[]" in s:
        raise ValueError("unexpected mux candidate")
    preamble = '''
/* Diagnostic read-only MM mux. No clock register writes are permitted. */
static const char * const a31_mm_ro_parents[] = {
''' + "".join(f'\t"{p}",\n' for p in parents) + '''};

static u8 a31_mm_ro_get_parent(struct clk_hw *hw)
{
	return mtk_mux_gate_clr_set_upd_ops.get_parent(hw);
}

static int a31_mm_ro_is_enabled(struct clk_hw *hw)
{
	return mtk_mux_gate_clr_set_upd_ops.is_enabled(hw);
}

static int a31_mm_ro_enable(struct clk_hw *hw)
{
	int state = a31_mm_ro_is_enabled(hw);

	/* Do not claim success when the bootloader left the gate off. */
	return state > 0 ? 0 : (state < 0 ? state : -EOPNOTSUPP);
}

static void a31_mm_ro_disable(struct clk_hw *hw)
{
	/* Preserve bootloader state; never write the gate register. */
}

static const struct clk_ops a31_mm_ro_ops = {
	.get_parent = a31_mm_ro_get_parent,
	.is_enabled = a31_mm_ro_is_enabled,
	.enable = a31_mm_ro_enable,
	.disable = a31_mm_ro_disable,
};
'''
    descriptor = (' GATE_CLR_SET_UPD_FLAGS(CLK_TOP_MM_SEL, "mm_sel", a31_mm_ro_parents, '
                  '0x40, 0x44, 0x48, 16, 3, 23, 0x4, 2, 0, a31_mm_ro_ops),\n')
    result = s.replace(anchor, preamble + anchor + descriptor, 1)
    return result, {"candidate_descriptors":237,"clock":"mm_sel","parents":parents,
        "policy":"read_bootloader_parent_and_gate_only",
        "enable_when_gate_off":"EOPNOTSUPP","dynamic_parent_switch_supported":False,
        "dynamic_dvfs_supported":False,"provider_registered":False,
        "hardware_verified":False,"flashable":False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("donor","stock","candidate","output","report"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    text, report = generate(a.donor.read_bytes(),a.stock.read_bytes(),a.candidate.read_bytes())
    a.output.write_text(text)
    a.report.write_text(json.dumps(report,indent=2)+"\n")


if __name__ == "__main__":
    main()

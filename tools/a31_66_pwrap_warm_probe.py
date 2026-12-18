#!/usr/bin/env python3
"""Integrate existing stock-backed warm-handoff predicate before PMIC writes.
This is compile-only, and does not alter either board authorization marker.
"""
import argparse
import difflib
import hashlib
import json
import re
from pathlib import Path

PIN = "5302f50bccbb2222dd6739e50a014e54c7edac9cfb7e12e90eb743c7812f7e8e"

def transform(old):
    if hashlib.sha256(old.encode()).hexdigest() != PIN:
        raise ValueError("unexpected guarded PWRAP source")
    probe_at = old.index("static int pwrap_probe(")
    probe_end = old.index("\n}", probe_at) + 2
    probe = old[probe_at:probe_end]
    assert probe.count("samsung,a31-pwrap-handoff-reviewed") == 1
    assert "static int a31_pwrap_handoff_check(" in old
    assert "static int __used a31_pwrap_mt6768_reg_offset(" in old
    anchor = "\tif (HAS_CAP(wrp->master->caps, PWRAP_CAP_DCM)) {"
    assert probe.count(anchor) == 1
    # The ordinary probe has already enabled all four clock handles. The
    # existing board gates are still required. Reuse the stock-backed offset
    # lookup rather than inferring that every donor table entry exists.
    helper = """
static int a31_pwrap_handoff_check(u32 mux, u32 wrap, u32 wacs,
				  u32 init, u32 status);
static int __used a31_pwrap_mt6768_reg_offset(enum pwrap_regs reg);

static int a31_pwrap_check_warm_probe(struct pmic_wrapper *wrp)
{
	static const enum pwrap_regs regs[] = {
		PWRAP_MUX_SEL, PWRAP_WRAP_EN, PWRAP_WACS2_EN,
		PWRAP_INIT_DONE2, PWRAP_WACS2_RDATA,
	};
	u32 values[ARRAY_SIZE(regs)];
	unsigned int i;
	int offset, ret;

	if (clk_get_rate(wrp->clk_spi) != 26000000 ||
	    clk_get_rate(wrp->clk_wrap) != 26000000)
		return -EINVAL;

	for (i = 0; i < ARRAY_SIZE(regs); i++) {
		offset = a31_pwrap_mt6768_reg_offset(regs[i]);
		if (offset < 0 || offset > 0xffc || (offset & 3))
			return -EINVAL;
		if (wrp->master->regs[regs[i]] != offset)
			return -EINVAL;
		values[i] = readl(wrp->base + offset);
	}
	ret = a31_pwrap_handoff_check(values[0], values[1], values[2],
				       values[3], values[4]);
	if (ret)
		dev_err(wrp->dev, "A31 PWRAP handoff not ready: %d\\n", ret);
	return ret;
}

"""
    gate = """
	/* No native PMIC writes unless the reviewed warm handoff is idle. */
	if (wrp->master->type == PWRAP_MT6768) {
		ret = a31_pwrap_check_warm_probe(wrp);
		if (ret)
			goto err_out4;
	}

"""
    changed = probe.replace(anchor, gate + anchor, 1)
    assert changed.index("samsung,a31-pwrap-handoff-reviewed") < changed.index("a31_pwrap_check_warm_probe(wrp)")
    assert changed.index("a31_pwrap_check_warm_probe(wrp)") < changed.index("pwrap_init(wrp)")
    assert "writel(" not in helper and "pwrap_write(" not in helper
    assert changed.count("goto err_out4;") == probe.count("goto err_out4;") + 1
    return old[:probe_at] + helper + changed + old[probe_end:]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    old = a.source.read_text()
    new = transform(old)
    a.output.mkdir(parents=True, exist_ok=True)
    path = "drivers/soc/mediatek/mtk-pmic-wrap.c"
    (a.output / "mt6768-pwrap-warm-probe.patch").write_text("".join(
        difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                             fromfile="a/"+path, tofile="b/"+path)))
    a.source.write_text(new)
    (a.output / "manifest.json").write_text(json.dumps({
        "input_sha256": PIN, "output_sha256": hashlib.sha256(new.encode()).hexdigest(),
        "existing_stock_backed_predicate_reused": True,
        "descriptor_offsets_checked_before_reads": True,
        "cold_init_allowed": False, "review_markers_changed": False,
        "runtime_verified": False, "flashable": False}, indent=2)+"\n")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Add a board-scoped, unregistered PMIC handoff diagnostic to the native wrapper.

No writes, clock manipulation, resets, cold initialization, IRQ registration,
regmap or child-device registration. The function is an integration candidate;
the existing driver's OF table and initcalls remain unchanged.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

NATIVE = "d6e89af85e3c302ac03233597e6c5fb079bcb1882783975ddb9e52b87d14c4d2"
STOCK = "34c537a80a6f77965201d78ff5dca66f8a7b413c"
GEO = "static bool __used a31_pwrap_mt6768_warm_ready("
PREDICATE = """static int a31_pwrap_handoff_check(u32 mux, u32 wrap, u32 wacs,
				  u32 init, u32 status)
{
	if (mux != 0 || wrap != 1 || wacs != 1)
		return -ENODEV;
	if (!a31_pwrap_mt6768_warm_ready(init, status))
		return -EAGAIN;
	return 0;
}
"""
DIAGNOSTIC = """/*
 * Read-only, unregistered A31 warm handoff candidate. Never run unless
 * board clock/power and early logging have been verified independently.
 */
static int __used a31_pwrap_handoff_diagnostic(struct platform_device *pdev)
{
	struct device_node *np = pdev->dev.of_node;
	struct resource *res;
	struct clk *spi, *wrap;
	void __iomem *base;
	u32 mux, enabled, wacs, init, status;
	int ret;
	static const enum pwrap_regs regs[] = {
		PWRAP_MUX_SEL, PWRAP_WRAP_EN, PWRAP_WACS2_EN,
		PWRAP_INIT_DONE2, PWRAP_WACS2_RDATA,
	};
	u32 values[ARRAY_SIZE(regs)];
	unsigned int i;

	if (!np || !of_machine_is_compatible("samsung,a31") ||
	    !of_device_is_compatible(np, "mediatek,mt6768-pwrap"))
		return -ENODEV;
	res = platform_get_resource_byname(pdev, IORESOURCE_MEM, "pwrap");
	if (!res || res->start != 0x1000d000 || resource_size(res) != 0x1000)
		return -EINVAL;

	spi = devm_clk_get(&pdev->dev, "spi");
	if (IS_ERR(spi))
		return PTR_ERR(spi);
	wrap = devm_clk_get(&pdev->dev, "wrap");
	if (IS_ERR(wrap))
		return PTR_ERR(wrap);
	/* Rate alone is not a proof of hardware power or gate state. */
	if (clk_get_rate(spi) != 26000000 || clk_get_rate(wrap) != 26000000)
		return -EINVAL;

	base = devm_ioremap_resource(&pdev->dev, res);
	if (IS_ERR(base))
		return PTR_ERR(base);
	for (i = 0; i < ARRAY_SIZE(regs); i++) {
		int offset = a31_pwrap_mt6768_reg_offset(regs[i]);

		if (offset < 0 || offset > 0xffc || (offset & 3))
			return -EINVAL;
		values[i] = readl(base + offset);
	}
	mux = values[0];
	enabled = values[1];
	wacs = values[2];
	init = values[3];
	status = values[4];
	ret = a31_pwrap_handoff_check(mux, enabled, wacs, init, status);
	dev_info(&pdev->dev,
		 "A31 PWRAP handoff mux=%x wrap=%x wacs=%x init=%x status=%x ret=%d\\n",
		 mux, enabled, wacs, init, status, ret);
	return ret;
}
"""

def generate(native, stock, header):
    if hashlib.sha256(native).hexdigest() != NATIVE:
        raise ValueError("unexpected native PWRAP")
    if hashlib.sha1(b"blob "+str(len(stock)).encode()+b"\0"+stock).hexdigest() != STOCK:
        raise ValueError("unexpected stock PWRAP HAL")
    src = native.decode()
    for fragment in ("WRAP_WR32(PMIC_WRAP_MUX_SEL, WRAPPER_MODE);",
                     "WRAP_WR32(PMIC_WRAP_WRAP_EN, 0x1);",
                     "WRAP_WR32(PMIC_WRAP_WACS2_EN, 0x1);",
                     "WRAP_WR32(PMIC_WRAP_INIT_DONE2, 0x1);"):
        if fragment not in stock.decode():
            raise ValueError("stock sequence differs: "+fragment)
    h = header.decode()
    if not re.search(r"(?m)^#define\s+WRAPPER_MODE\s+\(?0x?0?\)?(?:\s|$)", h):
        # Also accept decimal zero, but never infer a nonzero mux mode.
        if not re.search(r"(?m)^#define\s+WRAPPER_MODE\s+\(?0\)?(?:\s|$)", h):
            raise ValueError("unverified wrapper mux mode")
    if src.count(GEO) != 1 or '"mediatek,mt6768-pwrap"' in src:
        raise ValueError("unexpected activation state")
    start = src.index(GEO)
    end = src.index("\n}", start)+2
    readiness = src[start:end]
    if "readl" in readiness or "writel" in readiness:
        raise ValueError("unexpected non-pure predicate")
    result = src+"\n"+PREDICATE+"\n"+DIAGNOSTIC
    # The only new device access is a readl of a fixed, checked enum list.
    if any(k in DIAGNOSTIC for k in ("writel(", "pwrap_write(", "clk_prepare_enable(",
                                      "of_platform_populate(", "regmap_init(", "request_irq(")):
        raise ValueError("unexpected side effect")
    test = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32;
#define __used
#define PWRAP_STATE_INIT_DONE0 (1u << 21)
#define PWRAP_STATE_SYNC_IDLE0 (1u << 20)
#define PWRAP_GET_WACS_FSM(x) (((x) >> 16) & 7)
#define PWRAP_GET_WACS_REQ(x) (((x) >> 19) & 1)
#define PWRAP_WACS_FSM_IDLE 0
''' + readiness + "\n"+PREDICATE+r'''
int main(void)
{
    unsigned int cases=0;
    for (u32 mux=0; mux<3; mux++)
    for (u32 wrap=0; wrap<3; wrap++)
    for (u32 wacs=0; wacs<3; wacs++)
    for (u32 init=0; init<3; init++)
    for (u32 bits=0; bits<64; bits++) {
        u32 status=bits<<16;
        int expected;
        if (mux || wrap!=1 || wacs!=1) expected=-ENODEV;
        else if (init!=1 || bits!=48) expected=-EAGAIN;
        else expected=0;
        assert(a31_pwrap_handoff_check(mux,wrap,wacs,init,status)==expected);
        cases++;
    }
    assert(cases==5184);
    puts("PASS: 5184 PWRAP handoff snapshot cases");
}
'''
    return result,test

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("native","stock","header","output","reports"):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    src,test=generate(a.native.read_bytes(),a.stock.read_bytes(),a.header.read_bytes())
    a.reports.mkdir(parents=True,exist_ok=True)
    c=a.reports/"handoff-test.c"; exe=a.reports/"handoff-test"
    c.write_text(test)
    subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(c),"-o",str(exe)],check=True)
    result=subprocess.run([str(exe.resolve())],capture_output=True,text=True,check=True)
    (a.reports/"handoff-test.log").write_text(result.stdout)
    exe.unlink()
    a.output.write_text(src)
    (a.reports/"contract.json").write_text(json.dumps({
        "host_cases":5184,"board":"samsung,a31","mmio_base":"0x1000d000",
        "mmio_size":4096,"fixed_clock_rate_hz":26000000,
        "registered":False,"read_only":True,"hardware_verified":False,
        "flashable":False,"native_source_sha256":NATIVE,
        "stock_source_git_blob_sha1":STOCK},indent=2)+"\n")

if __name__=="__main__":
    main()

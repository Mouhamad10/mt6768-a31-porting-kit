#!/usr/bin/env python3
"""Repair MMC clock enable failure handling before adapting the A31 binding."""
import argparse
import hashlib
import subprocess
from pathlib import Path

PIN = "38134716aa1b186f6435b57a03154f5a534e500c7397f375a011b924a55d276c"


def change(text, before, after):
    if text.count(before) != 1:
        raise ValueError("unreviewed source anchor: " + repr(before))
    return text.replace(before, after)


def functions(text):
    start = text.index("static void msdc_gate_clock(")
    end = text.index("static void msdc_set_mclk(", start)
    return text[start:end]


def adapt(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unreviewed native MMC source")
    text = raw.decode()
    start = text.index("static int msdc_ungate_clock(")
    end = text.index("static void msdc_set_mclk(", start)
    new = """static int msdc_ungate_clock(struct msdc_host *host)
{
	struct clk *clks[] = {
		host->h_clk, host->bus_clk, host->src_clk,
		host->src_clk_cg, host->crypto_clk,
	};
	u32 val;
	int ret, i;

	for (i = 0; i < ARRAY_SIZE(clks); i++) {
		ret = clk_prepare_enable(clks[i]);
		if (ret)
			goto disable_clks;
	}

	ret = clk_bulk_prepare_enable(MSDC_NR_CLOCKS, host->bulk_clks);
	if (ret) {
		dev_err(host->dev, "Cannot enable pclk/axi/ahb clock gates\\n");
		goto disable_clks;
	}

	ret = readl_poll_timeout(host->base + MSDC_CFG, val,
				 (val & MSDC_CFG_CKSTB), 1, 20000);
	if (!ret)
		return 0;

	clk_bulk_disable_unprepare(MSDC_NR_CLOCKS, host->bulk_clks);
disable_clks:
	while (i > 0)
		clk_disable_unprepare(clks[--i]);

	return ret;
}

"""
    text = text[:start] + new + text[end:]
    # A failed optional lookup is not the same as a missing optional clock.
    # Propagate deferred probe and all other lookup errors.
    for field in ("bus_clk", "sys_clk_cg"):
        text = change(text, f"\tif (IS_ERR(host->{field}))\n\t\thost->{field} = NULL;",
                      f"\tif (IS_ERR(host->{field}))\n\t\treturn PTR_ERR(host->{field});")
    # The corrected ungate helper owns failure cleanup, including resume.
    text = change(text, "\t\tgoto release_clk;\n", "\t\tgoto clear_drvdata;\n")
    text = change(text, "release_clk:\n\tmsdc_gate_clock(host);\n\tplatform_set_drvdata(pdev, NULL);",
                  "\tmsdc_gate_clock(host);\nclear_drvdata:\n\tplatform_set_drvdata(pdev, NULL);")
    return text


HARNESS = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint32_t u32;
#define MSDC_NR_CLOCKS 3
#define MSDC_CFG 0
#define MSDC_CFG_CKSTB 1
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define dev_err(...) ((void)0)
struct clk { int id; int refs; };
struct clk_bulk_data { struct clk *clk; };
struct msdc_host {
    struct clk *h_clk, *bus_clk, *src_clk, *src_clk_cg, *crypto_clk;
    struct clk_bulk_data bulk_clks[MSDC_NR_CLOCKS];
    int *base;
    void *dev;
};
static int failure, attempt, enabled[8], disabled[8], ne, nd;
static int clk_prepare_enable(struct clk *clk)
{
    if (!clk) return 0;
    if (attempt++ == failure) return -EIO;
    assert(clk->refs == 0);
    clk->refs++;
    enabled[ne++] = clk->id;
    return 0;
}
static void clk_disable_unprepare(struct clk *clk)
{
    if (!clk) return;
    assert(clk->refs == 1);
    clk->refs--;
    disabled[nd++] = clk->id;
}
static int clk_bulk_prepare_enable(int n, struct clk_bulk_data *b)
{
    int i, ret;
    for (i=0;i<n;i++) {
        ret=clk_prepare_enable(b[i].clk);
        if (ret) {
            while (i>0) clk_disable_unprepare(b[--i].clk);
            return ret;
        }
    }
    return 0;
}
static void clk_bulk_disable_unprepare(int n, struct clk_bulk_data *b)
{
    while (n>0) clk_disable_unprepare(b[--n].clk);
}
static int poll(void)
{
    return attempt++ == failure ? -ETIMEDOUT : 0;
}
#define readl_poll_timeout(addr,val,condition,delay,timeout) \
    ((void)(addr), (void)(delay), (void)(timeout), (val)=1, (void)(condition), poll())
'''
MAIN = r'''
int main(void)
{
    int mmio=0, cases=0;
    /* optional bus, crypto, and three bulk gates can be absent. */
    for (int mask=0;mask<32;mask++) {
        struct clk c[8];
        struct msdc_host h = {.h_clk=&c[0],.bus_clk=(mask&1)?NULL:&c[1],
            .src_clk=&c[2],.src_clk_cg=&c[3],.crypto_clk=(mask&2)?NULL:&c[4],
            .bulk_clks={{(mask&4)?NULL:&c[5]},{(mask&8)?NULL:&c[6]},{(mask&16)?NULL:&c[7]}},.base=&mmio};
        int active=8;
        for(int i=0;i<5;i++) if(mask&(1<<i)) active--;
        /* Each possible single/bulk enable failure, poll timeout, success. */
        for (int fail=0;fail<=active+1;fail++) {
            for(int i=0;i<8;i++) c[i]=(struct clk){.id=i};
            failure=fail; attempt=ne=nd=0;
            int ret=msdc_ungate_clock(&h);
            if (fail<=active) {
                assert(ret==(fail==active?-ETIMEDOUT:-EIO));
                assert(ne==nd);
            } else {
                assert(ret==0 && ne==active && nd==0);
                msdc_gate_clock(&h);
            }
            assert(ne==nd);
            for(int i=0;i<ne;i++) assert(enabled[i]==disabled[nd-1-i]);
            for(int i=0;i<8;i++) assert(c[i].refs==0);
            cases++;
        }
    }
    printf("PASS: %d MMC clock enable/unwind cases\n",cases);
    return 0;
}
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("source","output","reports"):
        p.add_argument(n,type=Path)
    a=p.parse_args()
    raw=a.source.read_bytes()
    fixed=adapt(raw)
    a.reports.mkdir(parents=True,exist_ok=True)
    for name,source in (("before",raw.decode()),("after",fixed)):
        c=a.reports/(name+".c")
        exe=a.reports/(name+".test")
        c.write_text(HARNESS+functions(source)+MAIN)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-Wno-sign-compare",str(c),"-o",str(exe)],check=True)
        result=subprocess.run([str(exe.resolve())],cwd=a.reports,capture_output=True,text=True)
        (a.reports/(name+".log")).write_text(result.stdout+result.stderr+"\nreturncode="+str(result.returncode)+"\n")
        if (name=="after") != (result.returncode==0):
            raise RuntimeError("unexpected test result: "+name)
        exe.unlink()
    a.output.write_text(fixed)


if __name__=="__main__":
    main()

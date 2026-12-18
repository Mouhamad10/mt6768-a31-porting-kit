#!/usr/bin/env python3
"""Repair native PMIC wrapper clock cleanup without changing PMIC programming.

MT6768 register layout is not compatible with a blind MT6765 alias.
Keep DT binding disabled until its separate register/initialization audit passes.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

PIN = "ca9acc633b81d35742530e1ba7437d646fba63f63032931cd144a57cbbc66c0e"
STOCK_HEADER_BLOB = "5542c956fce4e7edf54887e313138be03bdcf6a0"

def correct(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unreviewed native PMIC wrapper")
    text = raw.decode()
    start = text.index("static int pwrap_probe(struct platform_device *pdev)")
    end = text.index("static struct platform_driver pwrap_drv", start)
    probe = text[start:end]
    for old in (
        "irq = platform_get_irq(pdev, 0);\n\tif (irq < 0) {\n\t\tret = irq;\n\t\tgoto err_out2;\n\t}",
        "if (IS_ERR(wrp->regmap)) {\n\t\tret = PTR_ERR(wrp->regmap);\n\t\tgoto err_out2;\n\t}",
    ):
        if probe.count(old) != 1:
            raise ValueError("unexpected probe error path")
        probe = probe.replace(old, old.replace("goto err_out2", "goto err_out4"))
    return text[:start] + probe + text[end:]

def audit(stock, native):
    if hashlib.sha1(b"blob " + str(len(stock)).encode() + b"\0" + stock).hexdigest() != STOCK_HEADER_BLOB:
        raise ValueError("unreviewed A315F pwrap header")
    stock_regs = dict((name,int(value,16)) for name,value in re.findall(
        r'(?m)^#define PMIC_WRAP_(\w+)\s+\(\(UINT32P\)\(PMIC_WRAP_BASE\+(0x[0-9a-fA-F]+)\)\)', stock.decode()))
    body, = re.findall(r'static int mt6765_regs\[\]\s*=\s*\{(.*?)\};', native, re.S)
    native_regs = {name:int(value,16) for name,value in re.findall(r'\[PWRAP_(\w+)\]\s*=\s*(0x[0-9a-fA-F]+)',body)}
    aliases = {"HIPRIO_ARB_EN":"HPRIO_ARB_EN","INT_EN":"INT0_EN","INT_FLG_RAW":"INT0_FLG_RAW",
               "INT_FLG":"INT0_FLG","INT_CLR":"INT0_CLR","WDT_SRC_EN":"WDT_SRC_EN_0"}
    equal, different, unresolved = {}, {}, []
    for name, value in native_regs.items():
        other = aliases.get(name,name)
        if other not in stock_regs:
            unresolved.append(name)
            continue
        row = {"native_mt6765":hex(value),"stock_mt6768":hex(stock_regs[other]),"stock_register":other}
        (equal if value==stock_regs[other] else different)[name]=row
    if not {"WACS2_CMD","WACS2_RDATA","WACS2_VLDCLR"} <= equal.keys():
        raise ValueError("unexpected common WACS2 offsets")
    if not {"INIT_DONE2","WACS2_EN","INT_EN","INT_CLR","WDT_UNIT","WDT_SRC_EN","HIPRIO_ARB_EN"} <= different.keys():
        raise ValueError("unexpected difference inventory")
    return {"same_offsets":equal,"different_offsets":different,"unresolved":unresolved,
            "mt6765_alias_allowed":False,"hardware_verified":False,"flashable":False}

def test(text, output):
    probe = text.split("static int pwrap_probe(struct platform_device *pdev)",1)[1].split("static struct platform_driver pwrap_drv",1)[0]
    labels = probe[probe.index("err_out4:"):probe.index("\n}\n",probe.index("err_out4:"))]
    irq_label,=re.findall(r'irq = platform_get_irq\(pdev, 0\);\s*if \(irq < 0\) \{\s*ret = irq;\s*goto (err_out\d);',probe)
    regmap_label,=re.findall(r'if \(IS_ERR\(wrp->regmap\)\) \{\s*ret = PTR_ERR\(wrp->regmap\);\s*goto (err_out\d);',probe)
    harness = """
#include <assert.h>
#include <stdio.h>
struct clocks {int clk_spi,clk_wrap,clk_sys,clk_tmr;};
static unsigned int seen;
static void clk_disable_unprepare(int clock) {
    assert(!(seen & (1u << clock)));
    seen |= 1u << clock;
}
static int run(int path) {
    struct clocks c={0,1,2,3}, *wrp=&c;
    int ret=-1;
    switch(path) {
    case 0: goto IRQ_LABEL;
    case 1: goto REGMAP_LABEL;
    case 2: goto err_out4;
    case 3: goto err_out3;
    case 4: goto err_out2;
    default: goto err_out1;
    }
""" .replace("IRQ_LABEL",irq_label).replace("REGMAP_LABEL",regmap_label) + labels + """
}
int main(void) {
    const unsigned int expect[]={15,15,15,7,3,1};
    for(int i=0;i<6;i++){
        seen=0;
        assert(run(i)==-1);
        assert(seen==expect[i]);
    }
    puts("PASS: six PMIC clock unwind cases");
    return 0;
}
"""
    output.write_text(harness)
    exe = output.with_suffix(".test")
    subprocess.run(["cc","-Wall","-Wextra","-Werror",str(output),"-o",str(exe)],check=True)
    result=subprocess.run([str(exe.resolve())],capture_output=True,text=True)
    exe.unlink()
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("native","stock_header","output","report_dir"):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    raw=a.native.read_bytes()
    fixed=correct(raw)
    a.report_dir.mkdir(parents=True,exist_ok=True)
    report=audit(a.stock_header.read_bytes(),raw.decode())
    for name,src in (("before",raw.decode()),("after",fixed)):
        result=test(src,a.report_dir/(name+".c"))
        (a.report_dir/(name+".log")).write_text(result.stdout+result.stderr+"\nreturncode="+str(result.returncode)+"\n")
        if (result.returncode==0)!=(name=="after"):
            raise RuntimeError("PMIC unwind regression: "+name)
    report["host_unwind_cases_passed"]=6
    report["native_error_paths_corrected"]=2
    (a.report_dir/"register-audit.json").write_text(json.dumps(report,indent=2)+"\n")
    a.output.write_text(fixed)

if __name__=="__main__":
    main()

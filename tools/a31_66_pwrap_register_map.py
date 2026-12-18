#!/usr/bin/env python3
"""MT6768 native PWRAP register lookup, with explicit unsupported registers.

The result is a compile-only adapter, not a new OF binding. Equal names
are address evidence, not proof of equivalent register semantics.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

NATIVE = "707a84afdb2e7e62fc0bc5c4516d9877c65eaba4fe2d89ec7c9c5b963876b827"
STOCK = "f588a8479c572d2774e961562635730a088adc71dae3de415f8898ecd1283768"
ALIASES = {"HIPRIO_ARB_EN":"HPRIO_ARB_EN","INT_EN":"INT0_EN",
           "INT_FLG_RAW":"INT0_FLG_RAW","INT_FLG":"INT0_FLG",
           "INT_CLR":"INT0_CLR","WDT_SRC_EN":"WDT_SRC_EN_0"}
REQUIRED = {"MUX_SEL":0,"WRAP_EN":4,"DIO_EN":8,"INIT_DONE2":0x94,
            "WACS2_CMD":0xc20,"WACS2_RDATA":0xc24,"WACS2_VLDCLR":0xc28}
UNSUPPORTED = {"CSLEXT_START","CSLEXT_END","STAUPD_PRD","SIDLY"}


def generate(native, stock):
    if hashlib.sha256(native).hexdigest()!=NATIVE or hashlib.sha256(stock).hexdigest()!=STOCK:
        raise ValueError("unreviewed sources")
    source = native.decode()
    enum = re.search(r'enum pwrap_regs\s*\{(.*?)\};',source,re.S)[1]
    clean = re.sub(r'/\*.*?\*/','',enum,flags=re.S)
    names = [s.strip() for s in clean.split(',') if s.strip()]
    if len(names)!=146 or len(set(names))!=146 or any(not re.fullmatch(r'PWRAP_\w+',s) for s in names):
        raise ValueError("unexpected native enum")
    rows = re.findall(r'^#define PMIC_WRAP_(\w+)\s+\(\(UINT32P\)\(PMIC_WRAP_BASE\+(0x[0-9a-fA-F]+)\)\)',stock.decode(),re.M)
    registers = {n:int(v,16) for n,v in rows}
    if len(rows)!=len(registers) or len(registers)!=257:
        raise ValueError("unexpected stock register inventory")
    mapped = {}
    for key in names:
        name=key.removeprefix("PWRAP_")
        if name in UNSUPPORTED:
            continue
        stockname=ALIASES.get(name,name)
        if stockname in registers:
            mapped[name]=registers[stockname]
    if len(mapped)!=109 or len(set(mapped.values()))!=109:
        raise ValueError("unexpected native lookup coverage")
    if any(v%4 or not 0<=v<=0xffc for v in mapped.values()):
        raise ValueError("offset outside first 4K window")
    if any(mapped.get(k)!=v for k,v in REQUIRED.items()):
        raise ValueError("WACS transport layout mismatch")
    # Do not represent an unmapped enum as offset zero.
    function = """
/* A31 stock-backed register lookup; no driver match or MMIO operations. */
static int __used a31_pwrap_mt6768_reg_offset(enum pwrap_regs reg)
{
	switch (reg) {
""" + "".join("\tcase PWRAP_"+k+": return 0x%03x;\n"%v for k,v in mapped.items()) + """	default: return -EOPNOTSUPP;
	}
}
"""
    # Confirm the native WACS status decoder against the stock bitfields.
    # This helper is a readiness predicate only; it never touches hardware.
    def define_line(text, name):
        line, = re.findall(r'(?m)^#define[ \t]+' + re.escape(name) +
                          r'(?:\(x\))?[ \t]+[^\n]+', text)
        return line
    native_macros = [define_line(source,k) for k in
        ("PWRAP_GET_WACS_RDATA","PWRAP_GET_WACS_FSM","PWRAP_GET_WACS_REQ",
         "PWRAP_STATE_SYNC_IDLE0","PWRAP_STATE_INIT_DONE0","PWRAP_WACS_FSM_IDLE")]
    stock_macros = [define_line(stock.decode(),k) for k in
        ("GET_WACS2_RDATA","GET_WACS2_FSM","GET_WACS2_REQ",
         "GET_SYNC_IDLE2","GET_WACS2_INIT_DONE2")]
    readiness = """
/* Conservative bootloader handoff predicate. Never initialize or write PMIC. */
static bool __used a31_pwrap_mt6768_warm_ready(u32 init_done, u32 status)
{
	return init_done == 1 &&
	       (status & PWRAP_STATE_INIT_DONE0) &&
	       (status & PWRAP_STATE_SYNC_IDLE0) &&
	       PWRAP_GET_WACS_FSM(status) == PWRAP_WACS_FSM_IDLE &&
	       !PWRAP_GET_WACS_REQ(status);
}
"""
    test = "#include <assert.h>\n#include <errno.h>\n#include <stdio.h>\n#include <stdint.h>\n#include <stdbool.h>\n#define __used\n#define BIT(n) (1u << (n))\ntypedef uint32_t u32;\n"
    test += "\n".join(native_macros+stock_macros)+"\n"
    test += "enum pwrap_regs {"+enum+"};\n"+function+readiness
    test += "int main(void) {\n"
    for key in names:
        name=key.removeprefix("PWRAP_")
        expected=str(mapped[name]) if name in mapped else "-EOPNOTSUPP"
        test += f"  assert(a31_pwrap_mt6768_reg_offset({key}) == {expected});\n"
    test += '  assert(a31_pwrap_mt6768_reg_offset((enum pwrap_regs)-1)==-EOPNOTSUPP);\n'
    test += '  assert(a31_pwrap_mt6768_reg_offset((enum pwrap_regs)146)==-EOPNOTSUPP);\n'
    test += '''
  unsigned int cases = 0;
  const u32 payloads[] = {0, 0xffffu, 0x5aa5u, 0xa55au};
  for (u32 bits=0; bits<128; ++bits)
    for (u32 init=0; init<4; ++init)
      for (unsigned int i=0; i<4; ++i) {
        u32 status=(bits<<16)|payloads[i];
        assert(PWRAP_GET_WACS_RDATA(status)==GET_WACS2_RDATA(status));
        assert(PWRAP_GET_WACS_FSM(status)==GET_WACS2_FSM(status));
        assert(PWRAP_GET_WACS_REQ(status)==GET_WACS2_REQ(status));
        assert(!!(status&PWRAP_STATE_SYNC_IDLE0)==GET_SYNC_IDLE2(status));
        assert(!!(status&PWRAP_STATE_INIT_DONE0)==GET_WACS2_INIT_DONE2(status));
        bool expected=init==1 && GET_WACS2_INIT_DONE2(status) &&
          GET_SYNC_IDLE2(status) && GET_WACS2_FSM(status)==0 &&
          !GET_WACS2_REQ(status);
        assert(a31_pwrap_mt6768_warm_ready(init,status)==expected);
        cases++;
      }
  assert(cases==2048);
  puts("PASS: all 146 native register IDs and two invalid IDs");
  puts("PASS: 2048 stock/native WACS status and warm handoff cases");
  return 0;
}
'''
    report={"mapped_registers":mapped,"unmapped_registers":[n for n in names if n.removeprefix("PWRAP_") not in mapped],
            "aliases":ALIASES,"native_enum_count":len(names),"host_cases":148,"wacs_status_cases":2048, "warm_ready_only":True,
            "stock_layout_matches_only":True,"provider_registered":False,"hardware_verified":False,"flashable":False}
    return source+"\n"+function+readiness,test,report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("native","stock","output","reportdir"):
        p.add_argument(n,type=Path)
    a=p.parse_args()
    source,test,report=generate(a.native.read_bytes(),a.stock.read_bytes())
    a.reportdir.mkdir(parents=True,exist_ok=True)
    c=a.reportdir/"lookup-test.c"; exe=a.reportdir/"lookup-test"
    c.write_text(test)
    subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(c),"-o",str(exe)],check=True)
    result=subprocess.run([str(exe.resolve())],check=True,capture_output=True,text=True)
    (a.reportdir/"lookup-test.log").write_text(result.stdout)
    exe.unlink()
    (a.reportdir/"register-map.json").write_text(json.dumps(report,indent=2)+"\n")
    a.output.write_text(source)


if __name__=="__main__":
    main()

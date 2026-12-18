#!/usr/bin/env python3
"""Exercise the actual compiled-candidate warm probe in a host-only mock.

No hardware access; the harness verifies that bad clock rates and invalid
descriptor offsets are rejected and that handoff results propagate.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

def extract(src, signature):
    start = src.index(signature)
    end = src.index("\n}", start) + 2
    return src[start:end]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("manifest", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    src = a.source.read_text()
    manifest = json.loads(a.manifest.read_text())
    assert manifest["arm64_compiled"]
    assert hashlib.sha256(src.encode()).hexdigest() == manifest["output_sha256"]
    fn = extract(src, "static int a31_pwrap_check_warm_probe(struct pmic_wrapper *wrp)")
    pred = extract(src, "static int a31_pwrap_handoff_check(u32 mux, u32 wrap, u32 wacs,\n\t\t\t\t  u32 init, u32 status)\n{")
    ready = extract(src, "static bool __used a31_pwrap_mt6768_warm_ready(")
    preamble = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <string.h>
typedef uint32_t u32;
#define __used
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define PWRAP_STATE_INIT_DONE0 (1u << 21)
#define PWRAP_STATE_SYNC_IDLE0 (1u << 20)
#define PWRAP_GET_WACS_FSM(x) (((x) >> 16) & 7)
#define PWRAP_GET_WACS_REQ(x) (((x) >> 19) & 1)
#define PWRAP_WACS_FSM_IDLE 0
enum pwrap_regs { PWRAP_MUX_SEL, PWRAP_WRAP_EN, PWRAP_WACS2_EN,
                  PWRAP_INIT_DONE2, PWRAP_WACS2_RDATA, NUM_REGS };
struct master { int regs[NUM_REGS]; };
struct pmic_wrapper { unsigned long clk_spi, clk_wrap; struct master *master;
                       unsigned char *base; int dev; };
static int offsets[NUM_REGS] = {0,4,0x90,0x94,0xc24};
static const int original[NUM_REGS] = {0,4,0x90,0x94,0xc24};
static unsigned char mmio[4096];
static unsigned reads;
static unsigned long clk_get_rate(unsigned long rate) { return rate; }
static int a31_pwrap_mt6768_reg_offset(enum pwrap_regs reg) { return offsets[reg]; }
static u32 readl(unsigned char *addr) {
    u32 value;
    assert(addr >= mmio && addr + 4 <= mmio + sizeof(mmio));
    assert((addr-mmio)%4==0);
    memcpy(&value, addr, sizeof(value));
    reads++;
    return value;
}
#define dev_err(...) ((void)0)
'''
    cases = r'''
static void snapshot(u32 mux,u32 wrap,u32 wacs,u32 init,u32 status) {
    const u32 vals[]={mux,wrap,wacs,init,status};
    for(unsigned i=0;i<NUM_REGS;i++) memcpy(mmio+original[i],&vals[i],4);
    reads=0;
}
int main(void) {
    struct master m;
    memcpy(m.regs,original,sizeof(original));
    struct pmic_wrapper w={26000000,26000000,&m,mmio,0};
    unsigned cases=0;
    for(unsigned i=0;i<3;i++)
    for(unsigned j=0;j<3;j++)
    for(unsigned k=0;k<3;k++)
    for(unsigned n=0;n<3;n++)
    for(unsigned bits=0;bits<64;bits++) {
        snapshot(i,j,k,n,bits<<16);
        int expected=(i||j!=1||k!=1)?-ENODEV:(n!=1||bits!=48)?-EAGAIN:0;
        assert(a31_pwrap_check_warm_probe(&w)==expected);
        assert(reads==5);
        cases++;
    }
    assert(cases==5184);
    for(unsigned which=0;which<2;which++) {
        snapshot(0,1,1,1,48u<<16);
        if(which) w.clk_spi=0; else w.clk_wrap=13000000;
        assert(a31_pwrap_check_warm_probe(&w)==-EINVAL && reads==0);
        w.clk_spi=w.clk_wrap=26000000;
        cases++;
    }
    const int invalid[]={-1,1,4096};
    for(unsigned i=0;i<NUM_REGS;i++) {
        for(unsigned j=0;j<ARRAY_SIZE(invalid);j++) {
            snapshot(0,1,1,1,48u<<16);
            offsets[i]=invalid[j];
            assert(a31_pwrap_check_warm_probe(&w)==-EINVAL && reads==i);
            offsets[i]=original[i];
            cases++;
        }
        snapshot(0,1,1,1,48u<<16);
        m.regs[i]=original[i]+4;
        assert(a31_pwrap_check_warm_probe(&w)==-EINVAL && reads==i);
        m.regs[i]=original[i];
        cases++;
    }
    assert(cases==5206);
    printf("PASS: %u warm-probe host cases\n",cases);
    return 0;
}
'''
    a.output.mkdir(parents=True, exist_ok=True)
    c = a.output / "warm-probe-test.c"
    c.write_text(preamble + "\n" + ready + "\n" + pred + "\n" + fn + "\n" + cases)
    exe = a.output / "warm-probe-test"
    subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(c),"-o",str(exe)],check=True)
    proc = subprocess.run([str(exe.resolve())],capture_output=True,text=True,check=True)
    exe.unlink()
    (a.output / "test.log").write_text(proc.stdout)
    print(proc.stdout,end="")
    (a.output / "manifest.json").write_text(json.dumps({
        "tested_candidate_sha256":manifest["output_sha256"],
        "host_cases":5206,"mock_mmio_only":True,"clock_rejection_tested":True,
        "invalid_offsets_rejected":True,"descriptor_mismatch_rejected":True,
        "hardware_verified":False,"flashable":False},indent=2)+"\n")

if __name__=="__main__":
    main()

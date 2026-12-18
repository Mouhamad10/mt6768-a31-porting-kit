#!/usr/bin/env python3
"""Reject failed PMIC read-test transactions instead of accepting stale data."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

PIN = "f9fc458c6906ebf296d70d4348dbc71578e28e7d045360bb02ae0e9e577222b1"
START = "static bool pwrap_pmic_read_test("
END = "\nstatic int pwrap_reset_spislave("
OLD = """	bool is_success;
	u32 rdata;

	pwrap_read(wrp, dew_regs[PWRAP_DEW_READ_TEST], &rdata);
	is_success = ((rdata & U16_MAX) == read_test_val);

	return is_success;
"""
NEW = """	u32 rdata;

	if (pwrap_read(wrp, dew_regs[PWRAP_DEW_READ_TEST], &rdata))
		return false;

	return (rdata & U16_MAX) == read_test_val;
"""

def extract(source):
    start = source.index(START)
    end = source.index(END, start)
    return source[start:end]

def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unexpected native PWRAP source")
    source = raw.decode()
    if source.count(OLD) != 1 or OLD not in extract(source):
        raise ValueError("unexpected read-test function")
    fixed = source.replace(OLD, NEW)
    return source, fixed

def test_source(fn):
    return r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint16_t u16;
#define U16_MAX UINT16_MAX
enum { PWRAP_DEW_READ_TEST };
struct pmic_wrapper { int unused; };
static int status, calls;
static u32 response;
static int pwrap_read(struct pmic_wrapper *wrp, u32 adr, u32 *result)
{
    (void)wrp;
    assert(adr == 0x40e);
    calls++;
    *result = response;
    return status;
}
''' + fn + r'''
int main(void)
{
    struct pmic_wrapper wrp = {0};
    const u32 regs[] = {0x40e};
    const u16 expected[] = {0, 0x5aa5, 0xa55a, 0xffff};
    const int errors[] = {0, -EIO, -ETIMEDOUT, -ENODEV, -EINVAL};
    const u32 high[] = {0, 0xffff0000u, 0xa5a50000u};
    int cases=0;
    for (unsigned i=0; i<4; i++)
      for (unsigned j=0; j<5; j++)
        for (unsigned k=0; k<3; k++)
          for (int match=0; match<2; match++) {
            status=errors[j];
            response=high[k] | (expected[i] ^ (match ? 0u : 1u));
            calls=0;
            assert(pwrap_pmic_read_test(&wrp,regs,expected[i]) == (!status && match));
            assert(calls==1);
            cases++;
          }
    assert(cases==120);
    puts("PASS: 120 PMIC read-test status and payload cases");
    return 0;
}
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("source","output","reports"): p.add_argument(arg,type=Path)
    a=p.parse_args()
    old,new=generate(a.source.read_bytes())
    a.reports.mkdir(parents=True,exist_ok=True)
    for label,source in (("before",old),("after",new)):
        c=a.reports/(label+".c"); exe=a.reports/(label+".test")
        c.write_text(test_source(extract(source)))
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(c),"-o",str(exe)],check=True)
        proc=subprocess.run([str(exe.resolve())],capture_output=True,text=True)
        (a.reports/(label+".log")).write_text(proc.stdout+proc.stderr+"\nreturncode="+str(proc.returncode)+"\n")
        exe.unlink()
        if label=="before" and proc.returncode==0: raise RuntimeError("negative control passed")
        if label=="after" and proc.returncode!=0: raise RuntimeError("corrected read test failed")
    a.output.write_text(new)
    (a.reports/"contract.json").write_text(json.dumps({"source_sha256":PIN,
        "output_sha256":hashlib.sha256(new.encode()).hexdigest(),"host_cases":120,
        "negative_control_rejected":True,"mt6768_probe_enabled":False,
        "hardware_verified":False,"flashable":False},indent=2)+"\n")

if __name__=="__main__": main()

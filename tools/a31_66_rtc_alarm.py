#!/usr/bin/env python3
"""Preserve unrelated RTC interrupt enables when acknowledging an alarm."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

PIN = '9ab77eeb176d87ed7eb7a456e2f350f8f73000d9ef706e951a582c49c0f601f4'
OLD = '''		rtc_update_irq(rtc->rtc_dev, 1, RTC_IRQF | RTC_AF);
		irqen = irqsta & ~RTC_IRQ_EN_AL;
		mutex_lock(&rtc->lock);
		if (regmap_write(rtc->regmap, rtc->addr_base + RTC_IRQ_EN,
				 irqen) == 0)
			mtk_rtc_write_trigger(rtc);'''
NEW = '''		rtc_update_irq(rtc->rtc_dev, 1, RTC_IRQF | RTC_AF);
		mutex_lock(&rtc->lock);
		if (regmap_update_bits(rtc->regmap, rtc->addr_base + RTC_IRQ_EN,
				       RTC_IRQ_EN_AL, 0) == 0)
			mtk_rtc_write_trigger(rtc);'''
PREAMBLE = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32;
typedef int irqreturn_t;
#define IRQ_NONE 0
#define IRQ_HANDLED 1
/* Symbolic mock register/flag values, not an MMIO emulator. */
#define RTC_IRQ_STA 2
#define RTC_IRQ_EN 4
#define RTC_IRQ_STA_AL 1u
#define RTC_IRQ_EN_AL 1u
#define RTC_IRQF 0x80
#define RTC_AF 0x20
struct mt6397_rtc { void *regmap; void *rtc_dev; u32 addr_base; int lock; };
static u32 status, enables;
static int read_fail, write_fail, locked, reported, triggered, writes;
static int regmap_read(void *m, u32 addr, u32 *v) {
    (void)m; assert(addr==0x100+RTC_IRQ_STA); if(read_fail) return -EIO;
    *v=status; return 0;
}
static void mutex_lock(int *p) { (void)p; assert(!locked); locked=1; }
static void mutex_unlock(int *p) { (void)p; assert(locked); locked=0; }
static void rtc_update_irq(void *p, int n, int flags) {
    (void)p; assert(n==1 && flags==(RTC_IRQF|RTC_AF)); reported++;
}
static int __attribute__((unused)) regmap_write(void *m, u32 addr, u32 val) {
    (void)m; assert(locked && addr==0x100+RTC_IRQ_EN); writes++;
    if(write_fail) return -EIO;
    enables=val; return 0;
}
static int __attribute__((unused)) regmap_update_bits(void *m,u32 addr,u32 mask,u32 val) {
    return regmap_write(m,addr,(enables & ~mask)|(val & mask));
}
static int mtk_rtc_write_trigger(struct mt6397_rtc *r) {
    (void)r; assert(locked); triggered++; return 0;
}
'''
TEST = r'''
int main(void) {
    struct mt6397_rtc rtc={.addr_base=0x100}; unsigned cases=0;
    for(u32 s=0;s<16;s++) for(u32 e=0;e<16;e++)
    for(read_fail=0;read_fail<2;read_fail++) for(write_fail=0;write_fail<2;write_fail++) {
        status=s; enables=e; locked=reported=triggered=writes=0;
        int alarm=!read_fail && (s & RTC_IRQ_STA_AL);
        int ret=mtk_rtc_irq_handler_thread(0,&rtc);
        if(ret!=(alarm?IRQ_HANDLED:IRQ_NONE) || locked || reported!=alarm ||
           writes!=alarm || triggered!=(alarm && !write_fail) ||
           enables!=(alarm && !write_fail ? e & ~RTC_IRQ_EN_AL : e)) {
            fprintf(stderr,"FAIL status=%u enable=%u read=%d write=%d actual=%u\n",s,e,read_fail,write_fail,enables);
            return 1;
        }
        cases++;
    }
    assert(cases==1024); puts("PASS: 1024 RTC alarm enable preservation cases"); return 0;
}
'''

def handler(src):
    i=src.index('static irqreturn_t mtk_rtc_irq_handler_thread(')
    return src[i:src.index('\n}',i)+2]

def run(native, out, report):
    if hashlib.sha256(native).hexdigest()!=PIN: raise ValueError('unpinned RTC source')
    src=native.decode(); h=handler(src)
    if h.count(OLD)!=1 or h.count('u32 irqsta, irqen;')!=1: raise ValueError('unexpected IRQ handler')
    fixed=h.replace(OLD,NEW).replace('u32 irqsta, irqen;','u32 irqsta;')
    result=src.replace(h,fixed,1)
    report.mkdir(parents=True,exist_ok=True)
    for label,body in [('before',h),('after',fixed)]:
        c=report/(label+'.c'); exe=report/(label+'.exe')
        c.write_text(PREAMBLE+body+TEST)
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(c),'-o',str(exe)],check=True)
        p=subprocess.run([str(exe.resolve())],capture_output=True,text=True)
        (report/(label+'.log')).write_text(p.stdout+p.stderr)
        exe.unlink()
        if label=='before' and p.returncode!=1: raise ValueError('negative control did not reproduce bug')
        if label=='after' and (p.returncode or 'PASS: 1024 RTC alarm enable preservation cases' not in p.stdout): raise ValueError('regression failed')
    out.write_text(result)
    (report/'contract.json').write_text(json.dumps({'source_sha256':PIN,'corrected_sha256':hashlib.sha256(result.encode()).hexdigest(),'host_cases':1024,'negative_control_rejected':True,'nvmem_registered':False,'hardware_verified':False,'flashable':False},indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('source','output','reports'): p.add_argument(n,type=Path)
    a=p.parse_args(); run(a.source.read_bytes(),a.output,a.reports)

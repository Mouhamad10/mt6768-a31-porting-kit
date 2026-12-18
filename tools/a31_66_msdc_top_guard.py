#!/usr/bin/env python3
"""Require the verified MT6768 TOP window; retain legacy optional behavior."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

PIN = '9e4d5024b3d7bb50f684def454950e945881627568e01e91f80c3e26f2ff9d4a'
OLD = '''\tres = platform_get_resource(pdev, IORESOURCE_MEM, 1);
\tif (res) {
\t\thost->top_base = devm_ioremap_resource(&pdev->dev, res);
\t\tif (IS_ERR(host->top_base))
\t\t\thost->top_base = NULL;
\t}
'''
HELPER = '''static int msdc_map_top(struct platform_device *pdev, struct msdc_host *host,
\t\t\tbool required)
{
\tstruct resource *res;

\tres = platform_get_resource(pdev, IORESOURCE_MEM, 1);
\tif (!res)
\t\treturn required ? -EINVAL : 0;

\thost->top_base = devm_ioremap_resource(&pdev->dev, res);
\tif (IS_ERR(host->top_base)) {
\t\tint ret = PTR_ERR(host->top_base);

\t\thost->top_base = NULL;
\t\treturn required ? ret : 0;
\t}
\treturn 0;
}
'''
PROBE = 'static int msdc_drv_probe(struct platform_device *pdev)\n'

def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('unexpected MMC input')
    source = raw.decode()
    assert source.count(OLD) == source.count(PROBE) == 1
    assert '\t\treturn dev_err_probe(&pdev->dev, -ENODEV,\n\t\t\t"MT6768 candidate: board runtime validation pending\\n");' in source
    source = source.replace(PROBE, HELPER+'\n'+PROBE)
    probe = source.index(PROBE)
    before, body = source[:probe], source[probe:]
    assert body.count('\tstruct resource *res;\n') == 1
    body = body.replace('\tstruct resource *res;\n','',1)
    body = body.replace(OLD, '\tret = msdc_map_top(pdev, host,\n\t\t\t   of_device_get_match_data(&pdev->dev) == &mt6768_compat);\n\tif (ret)\n\t\treturn dev_err_probe(&pdev->dev, ret, "Failed to map MSDC TOP\\n");\n')
    return before+body

def test_source():
    return '''#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <errno.h>
#include <stdio.h>
#define IORESOURCE_MEM 0
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
struct device { int unused; };
struct resource { int unused; };
struct platform_device { struct device dev; };
struct msdc_host { void *top_base; };
static struct resource resource;
static bool present;
static int error, maps;
static struct resource *platform_get_resource(struct platform_device *p, int type, int index)
{ (void)p; assert(type==IORESOURCE_MEM && index==1); return present ? &resource : NULL; }
static void *devm_ioremap_resource(struct device *d, struct resource *r)
{ (void)d; assert(r==&resource); maps++; return error ? (void *)(intptr_t)error : r; }
'''+HELPER+'''
int main(void) {
    struct platform_device p = {0};
    const int errors[] = {0,-EINVAL,-ENOMEM,-EBUSY,-517};
    unsigned int count=0;
    for (int required=0; required<=1; required++)
        for (int exists=0; exists<=1; exists++)
            for (unsigned int i=0;i<sizeof(errors)/sizeof(errors[0]);i++) {
                struct msdc_host h={0};
                present=exists; error=errors[i]; maps=0;
                int want=required ? (!exists ? -EINVAL : error) : 0;
                assert(msdc_map_top(&p,&h,required)==want);
                assert(maps==exists);
                assert(h.top_base==((exists && !error) ? &resource : NULL));
                count++;
            }
    assert(count==20);
    puts("PASS: 20 MSDC TOP resource mapping cases");
}
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('source','output','reports'): p.add_argument(arg,type=Path)
    a=p.parse_args(); raw=a.source.read_bytes(); result=generate(raw)
    a.reports.mkdir(parents=True,exist_ok=True)
    c=a.reports/'top-test.c'; exe=a.reports/'top-test'; c.write_text(test_source())
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(c),'-o',str(exe)],check=True)
    proc=subprocess.run([str(exe.resolve())],check=True,capture_output=True,text=True)
    (a.reports/'top-test.log').write_text(proc.stdout); exe.unlink(); a.output.write_text(result)
    (a.reports/'top-contract.json').write_text(json.dumps({'source_sha256':PIN,'output_sha256':hashlib.sha256(result.encode()).hexdigest(),'host_cases':20,'mt6768_top_required':True,'legacy_optional_behavior_preserved':True,'probe_blocked':True,'hardware_verified':False,'flashable':False},indent=2)+'\n')

if __name__=='__main__': main()

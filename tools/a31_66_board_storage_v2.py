#!/usr/bin/env python3
"""A315F offline SD supply adaptation; preserve the donor IRQ polarity pending review."""
import argparse
import json
from pathlib import Path
from a31_66_board_storage import parse, run, require, cells, sha

SD_PIN = '7166f5d618fe4379cf583d6b31ae1f1fb61b042a8668da754da4dc77822acb1f'
REG = '/pwrap@1000d000/mt6358-pmic/mt6358regulator/'

def adapt(boot, candidate):
    sd, report = run(boot, candidate)
    require(sha(sd) == SD_PIN, 'unexpected GPIO correction')
    working = boot[0x11af840:0x11af840+99239]
    w, _ = parse(working)
    c, pos = parse(sd)
    old, new = '/msdc@11240000', '/mmc@11240000'
    wr, cr, wrong = w[REG+'ldo_vmch'], c[REG+'ldo_vmch'], c[REG+'VMCH_EINT_LOW']
    require({k:v for k,v in wr.items() if k!='phandle'} == {k:v for k,v in cr.items() if k!='phandle'}, 'VMCH constraints differ')
    require(w[old]['vmmc-supply'] == wr['phandle'] == cells(0x3d), 'working supply changed')
    require(c[new]['vmmc-supply'] == wrong['phandle'] == cells(0x66) and cr['phandle'] == cells(0xe6), 'candidate supply changed')
    require([p for p,n in c.items() if n.get('phandle') == cr['phandle']] == [REG+'ldo_vmch'], 'nonunique phandle')
    require(not [(p,k) for p,n in c.items() for k,v in n.items() if k.endswith('-supply') and v == cr['phandle']], 'VMCH already used')
    off = pos[new,'vmmc-supply']
    out = bytearray(sd); out[off:off+4] = cr['phandle']; out = bytes(out)
    c[new]['vmmc-supply'] = cr['phandle']
    require(parse(out)[0] == c and len(out) == len(sd), 'unintended supply changes')
    require(sum(a != b for a,b in zip(sd,out)) == 1, 'unexpected byte delta')
    ip = '/intpol-controller@0'; gic = '/interrupt-controller'
    require(w['/']['interrupt-parent'] == w[ip]['phandle'] == cells(1), 'working IRQ parent changed')
    require(w[ip]['interrupt-parent'] == w[gic]['phandle'] == cells(0x11), 'working parent chain changed')
    require(c['/']['interrupt-parent'] == c[gic]['phandle'] == cells(1), 'candidate IRQ parent changed')
    require(w[ip]['reg'] == c[ip]['reg'], 'sysirq range differs')
    for addr, irq in [('11230000',100),('11240000',101)]:
        require(w['/msdc@'+addr]['interrupts'] == cells(0,irq,8), 'working IRQ changed')
        require(c['/mmc@'+addr]['interrupts'] == cells(0,irq,4,0), 'candidate IRQ changed')
    report.update({'corrected_dtb_sha256':sha(out),'total_changed_bytes':sum(a!=b for a,b in zip(candidate,out)),
        'sd_supply':{'before':'VMCH_EINT_LOW','after':'ldo_vmch','original_phandle':'0x66','corrected_phandle':'0xe6','regulator_properties_preserved':True},
        'irq_polarity':{'working_parent':'mediatek,mt6577-sysirq','candidate_parent':'arm,gic-v3','same_sysirq_range':True,'flags_changed':False,'reason':'Legacy polarity inverter handles active-low SPI; native GIC rejects low SPI without intermediary. Requires native sysirq binding and hierarchy review.'},
        'remaining_blockers':['MMC and PWRAP native compatible data absent','Native sysirq hierarchy and interrupt polarity validation','MSDC top tuning window validation','Native MT6358 regulator binding validation','Physical boot not performed'], 'flashable':False})
    require(report['total_changed_bytes']==2,'unexpected combined byte delta')
    return out,report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('boot','candidate','output','report'):p.add_argument(k,type=Path)
    a=p.parse_args(); data,r=adapt(a.boot.read_bytes(),a.candidate.read_bytes());a.output.write_bytes(data);a.report.write_text(json.dumps(r,indent=2)+'\n')

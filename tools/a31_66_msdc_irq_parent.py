#!/usr/bin/env python3
"""Restore the A315F MSDC SPI polarity through its native SYSIRQ hierarchy."""
import argparse, hashlib, json, struct
from pathlib import Path
from a31_66_msdc_top_ownership import parse, cells, require

PINS = ('015e1261036d62db53c3544541b795d30e0ecc20cb80e9998ca5dfd5bc15c7be',
        'f185d3647bbc8dd7b686516ec30dcbf4d22ae3b3d3f41353a9e0efa249bb0453',
        '5c58b3c60343e5ca43e65944c43aba41c8ca871e9b155d765d25d05adf6be5b8',
        '1f661821172abaee5310141f82157a02f5a4518f8a32af5d88fc5e99a49af8a2')
STOCK_DTB = '2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8'

def sha(b): return hashlib.sha256(b).hexdigest()

def run(boot, candidate, sysirq, gic):
    require(tuple(map(sha,(boot,candidate,sysirq,gic)))==PINS,'unpinned inputs')
    require(b'fwspec->param_count != 3' in sysirq and b'gic_fwspec.fwnode = domain->parent->fwnode' in sysirq and b'type = IRQ_TYPE_LEVEL_HIGH;' in sysirq and b'fwspec->param_count < 3' in gic,'native IRQ contract changed')
    offset=0x11af840; size=struct.unpack_from('>I',boot,offset+4)[0]; stock=boot[offset:offset+size]
    require(sha(stock)==STOCK_DTB,'stock DTB changed')
    w,_=parse(stock); c,ends=parse(candidate)
    ip='/intpol-controller@0'; ic='/interrupt-controller'
    for nodes in (w,c):
        require(nodes[ip]['compatible']==b'mediatek,mt6577-sysirq\0' and nodes[ip]['reg']==cells(0,0xc53a650,0,0x50) and nodes[ip]['#interrupt-cells']==cells(3) and nodes[ip]['interrupt-parent']==nodes[ic]['phandle'],'unexpected SYSIRQ topology')
    require(w['/']['interrupt-parent']==w[ip]['phandle'] and c['/']['interrupt-parent']==c[ic]['phandle'],'unexpected inherited IRQ parent')
    require(w[ic]['#interrupt-cells']==cells(3) and c[ic]['#interrupt-cells']==cells(4),'unexpected GIC cell count')
    h=list(struct.unpack_from('>10I',candidate))
    require(h[1]==len(candidate) and h[2]+h[9]==h[3] and h[3]+h[8]==len(candidate),'unexpected FDT layout')
    strings=candidate[h[3]:h[3]+h[8]]
    def prop(name,val):
        key=name.encode()+b'\0'; idx=strings.index(key)
        return cells(3,len(val),idx)+val+b'\0'*((-len(val))%4)
    edits=[]; changes=[]
    for base,spi in ((0x11230000,100),(0x11240000,101)):
        old=f'/msdc@{base:x}'; host=f'/mmc@{base:x}'
        require('interrupt-parent' not in w[old] and 'interrupt-parent' not in c[host] and 'interrupts-extended' not in c[host],'unexpected explicit parent')
        require(w[old]['interrupts']==cells(0,spi,8) and c[host]['interrupts']==cells(0,spi,4,0),'unexpected MMC interrupt')
        require(spi < 0x50*8,'SPI outside polarity register capacity')
        tag=host[1:].encode()+b'\0'; prefix=cells(1)+tag+b'\0'*((-len(tag))%4)
        start=candidate.index(prefix,h[2],ends[host]); require(candidate.count(prefix)==1,'duplicate host node')
        before=prop('interrupts',c[host]['interrupts']); after=prop('interrupts',w[old]['interrupts'])+prop('interrupt-parent',c[ip]['phandle'])
        segment=candidate[start:ends[host]]
        require(segment.count(before)==1,'ambiguous interrupt property')
        at=start+segment.index(before); edits.append((at,before,after))
        c[host]['interrupts']=w[old]['interrupts']; c[host]['interrupt-parent']=c[ip]['phandle']
        changes.append({'node':host,'spi':spi,'before':[0,spi,4,0],'after':[0,spi,8],'sysirq_phandle':int.from_bytes(c[ip]['phandle'],'big'),'gic_parent_type':'level-high after polarity inversion'})
    result=bytearray(candidate); delta=0
    for at,before,after in sorted(edits,reverse=True):
        require(result[at:at+len(before)]==before,'unexpected property bytes'); result[at:at+len(before)]=after; delta+=len(after)-len(before)
    h[1]+=delta; h[3]+=delta; h[9]+=delta; result[:40]=struct.pack('>10I',*h); result=bytes(result)
    actual,_=parse(result); require(actual==c,'unintended DT change')
    return result,{'input_sha256':sha(candidate),'output_sha256':sha(result),'stock_dtb_sha256':STOCK_DTB,'native_sysirq_sha256':PINS[2],'native_gic_sha256':PINS[3],'changes':changes,'properties_changed':4,'byte_growth':delta,'hardware_verified':False,'flashable':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('boot','candidate','sysirq','gic','output','report'): p.add_argument(arg,type=Path)
    a=p.parse_args(); result,report=run(*(getattr(a,k).read_bytes() for k in ('boot','candidate','sysirq','gic'))); a.output.write_bytes(result); a.report.write_text(json.dumps(report,indent=2)+'\n')

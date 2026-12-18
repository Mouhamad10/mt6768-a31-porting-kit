#!/usr/bin/env python3
"""Offline A315F storage IRQ hierarchy candidate, not a flashable DTB."""
import argparse, json, struct
from pathlib import Path
from a31_66_board_storage import parse, cells, sha, require

BASE_PIN = 'b8acbdb858546660f07cfc7fae8b93b4f3e6327faeed15a7eb49c9d0a92f940a'
STOCK_PIN = '2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8'
NATIVE_PIN = '5c58b3c60343e5ca43e65944c43aba41c8ca871e9b155d765d25d05adf6be5b8'
TARGETS = (('/mmc@11230000','/msdc@11230000',100,8),
           ('/mmc@11240000','/msdc@11240000',101,8),
           ('/pwrap@1000d000','/pwrap@1000d000',194,4))

def adapt(base, stock, native):
    require((sha(base),sha(stock),sha(native)) == (BASE_PIN,STOCK_PIN,NATIVE_PIN),'unpinned input')
    require(all(x in native for x in (b'mediatek,mt6577-sysirq',b'fwspec->param_count != 3',b'type = IRQ_TYPE_LEVEL_HIGH;',b'irq_domain_alloc_irqs_parent')), 'native contract changed')
    d,pos = parse(base); w,_ = parse(stock)
    sysirq='/intpol-controller@0'; gic='/interrupt-controller'
    require(d[sysirq]['reg']==w[sysirq]['reg']==cells(0,0xc53a650,0,0x50),'polarity register range')
    require(d[sysirq]['#interrupt-cells']==w[sysirq]['#interrupt-cells']==cells(3),'sysirq specifier')
    require(d['/']['interrupt-parent']==d[gic]['phandle']==d[sysirq]['interrupt-parent']==cells(1),'candidate parent chain')
    require(w['/']['interrupt-parent']==w[sysirq]['phandle'] and w[sysirq]['interrupt-parent']==w[gic]['phandle'],'stock parent chain')
    parent=d[sysirq]['phandle']; require(parent==cells(0xb6),'candidate sysirq phandle')
    require([n for n,p in d.items() if p.get('phandle')==parent]==[sysirq],'ambiguous phandle')
    h=list(struct.unpack_from('>10I',base)); off,strings,strsize,ssize=h[2],h[3],h[8],h[9]
    require(h[1]==len(base)==strings+strsize and off+ssize==strings,'unreviewed FDT layout')
    names=base[strings:strings+strsize]
    nameoff=struct.unpack_from('>I',base,pos['/','interrupt-parent']-4)[0]
    require(names[nameoff:].split(b'\0',1)[0]==b'interrupt-parent','bad name offset')
    edits=[]; report=[]
    for path,old,irq,flags in TARGETS:
        require('interrupt-parent' not in d[path] and 'interrupts-extended' not in d[path] and 'interrupt-parent' not in w[old],'unexpected override')
        require(d[path]['interrupts']==cells(0,irq,4,0) and w[old]['interrupts']==cells(0,irq,flags),'IRQ identity changed')
        require(0<=irq<0x50*8,'IRQ outside sysirq capacity')
        owners=[]
        for node,props in d.items():
            v=props.get('interrupts',b''); current=node
            while 'interrupt-parent' not in d[current] and current!='/':
                current=current.rsplit('/',1)[0] or '/'
            if d[current].get('interrupt-parent')==cells(1) and len(v)%16==0:
                if any(a==0 and b==irq for a,b,_,_ in struct.iter_unpack('>4I',v)): owners.append(node)
        require(owners==[path],'duplicate direct GIC SPI')
        start=pos[path,'interrupts']-12
        _,length,no=struct.unpack_from('>3I',base,start)
        require(length==16 and names[no:].split(b'\0',1)[0]==b'interrupts','bad property')
        old_prop=base[start:start+28]
        replacement=cells(3,12,no,0,irq,flags)+cells(3,4,nameoff)+parent
        require(old_prop[12:]==d[path]['interrupts'],'bad payload')
        edits.append((start,start+28,replacement))
        d[path]['interrupts']=cells(0,irq,flags); d[path]['interrupt-parent']=parent
        report.append({'node':path,'spi':irq,'old_parent':'gic-v3','new_parent':'sysirq','before_flags':4,'after_flags':flags})
    out=bytearray(base)
    for a,b,v in sorted(edits,reverse=True): out[a:b]=v
    delta=len(out)-len(base); h[1]+=delta;h[3]+=delta;h[9]+=delta;struct.pack_into('>10I',out,0,*h)
    out=bytes(out)
    require(parse(out)[0]==d,'unexpected semantic change')
    require(delta==36 and out[h[3]:]==names,'unexpected structure/string change')
    return out, {'base_sha256':BASE_PIN,'stock_dtb_sha256':STOCK_PIN,'native_source_sha256':NATIVE_PIN,'candidate_sha256':sha(out),'changes':report,'delta_bytes':delta,'root_gic_parent_unchanged':True,'physical_validation':False,'flashable':False,'remaining':['native MMC/PWRAP binding data','regulator child binding','validate sysirq with actual board']}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('base','stock','native','output','report'): p.add_argument(n,type=Path)
    a=p.parse_args();out,report=adapt(a.base.read_bytes(),a.stock.read_bytes(),a.native.read_bytes());a.output.write_bytes(out);a.report.write_text(json.dumps(report,indent=2)+'\n')

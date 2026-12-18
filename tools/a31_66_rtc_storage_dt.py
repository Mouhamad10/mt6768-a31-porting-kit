#!/usr/bin/env python3
"""Compose the audited RTC-dedup v2 DT with A31 identity and stock storage IRQs. Offline only."""
import argparse, hashlib, json, struct
from pathlib import Path
from a31_66_rtc_dedup import parse, cell, check
PINS = ('c452eaf9e1c20b58beb5469ab0838046f0cbad80eede20db752f06ffdeccbaff',
        '2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8',
        '5c58b3c60343e5ca43e65944c43aba41c8ca871e9b155d765d25d05adf6be5b8',
        '1f661821172abaee5310141f82157a02f5a4518f8a32af5d88fc5e99a49af8a2')
def sha(b): return hashlib.sha256(b).hexdigest()
def cells(*v): return b''.join(map(cell,v))
def transform(data, stock, sysirq, gic):
    check(tuple(map(sha,(data,stock,sysirq,gic)))==PINS,'unpinned inputs')
    h,n,ends,names=parse(data); _,s,_,_=parse(stock)
    irq='/intpol-controller@0'; ctl='/interrupt-controller'; pmic='/pwrap@1000d000/mt6358-pmic'; rtc=pmic+'/mt6358rtc'
    check(n['/']['model']==b'Samsung Galaxy A31\0' and n['/']['compatible']==s['/']['compatible']==b'mediatek,MT6768\0','board identity differs')
    check(n[irq]['compatible']==s[irq]['compatible']==b'mediatek,mt6577-sysirq\0','sysirq match')
    check(n[irq]['reg']==s[irq]['reg']==cells(0,0x0c53a650,0,0x50),'sysirq layout')
    check(n[irq]['#interrupt-cells']==s[irq]['#interrupt-cells']==cell(3),'sysirq cells')
    check(n[irq]['interrupt-parent']==n[ctl]['phandle']==n['/']['interrupt-parent']==cell(1),'candidate GIC ancestry')
    check(s[irq]['interrupt-parent']==s[ctl]['phandle'] and s['/']['interrupt-parent']==s[irq]['phandle'],'stock ancestry')
    check(n[ctl]['compatible']==s[ctl]['compatible']==b'arm,gic-v3\0','GIC compatible')
    check(n[irq]['phandle']==cell(0xb6),'sysirq phandle')
    for frag in (b'fwspec->param_count != 3',b'IRQ_TYPE_LEVEL_LOW',b'IRQ_TYPE_LEVEL_HIGH',b'irq_domain_alloc_irqs_parent'):
        check(frag in sysirq,'sysirq source contract')
    check(b'fwspec->param_count < 3' in gic,'GIC translation contract')
    check(n[pmic+'/mt6358_rtc']['status']==b'disabled\0' and 'status' not in n[rtc],'RTC dedup missing')
    check(n[pmic+'/mtk_gauge']['nvmem-cells']==cells(0x35,0x36),'gauge cell linkage')
    check(n[pmic+'/mtk_gauge']['nvmem-cell-names']==b'initialization\0state-of-charge\0','gauge names')
    for name,off,ph in [('fg_init',0,0x35),('fg_soc',1,0x36),('ext_32k',2,0xca)]:
        check(n[rtc+'/'+name]['reg']==cells(off,1) and n[rtc+'/'+name]['phandle']==cell(ph),'RTC cell contract')
    check(n[rtc+'/ext_32k']['bits']==cells(6,1),'ext32k mask')
    check(n['/mmc@11240000']['cd-gpios']==cells(0x31,18,0) and n['/mmc@11240000']['vmmc-supply']==cell(0xe6),'storage v2 corrections missing')
    changes={('/', 'compatible'): b'samsung,a31\0mediatek,MT6768\0'}
    for path,old,spi,flags in [('/mmc@11230000','/msdc@11230000',100,8),('/mmc@11240000','/msdc@11240000',101,8),('/pwrap@1000d000','/pwrap@1000d000',194,4)]:
        check(n[path]['interrupts']==cells(0,spi,4,0) and 'interrupt-parent' not in n[path],'candidate interrupt contract')
        check(s[old]['interrupts']==cells(0,spi,flags) and s[old].get('interrupt-parent',s['/']['interrupt-parent'])==s[irq]['phandle'],'stock interrupt contract')
        check(spi<0x50*8,'SYSIRQ range')
        changes[path,'interrupts']=s[old]['interrupts']; changes[path,'interrupt-parent']=n[irq]['phandle']
    def prop(key,val):
        index=names.index(key.encode()+b'\0');return cells(3,len(val),index)+val+b'\0'*((-len(val))%4)
    block=data[h[2]:h[2]+h[9]]; out=bytearray(); stack=[]; i=0; done=set()
    while i<len(block):
        start=i; tok=struct.unpack_from('>I',block,i)[0];i+=4
        if tok==1:
            end=block.index(0,i);stack.append(block[i:end].decode());i=(end+4)&~3
        elif tok==2:
            path='/'.join(stack) or '/'
            for (p,key),val in changes.items():
                if p==path and (p,key) not in done:
                    check(key not in n[p],'missed existing property');out+=prop(key,val);done.add((p,key))
            stack.pop()
        elif tok==3:
            length,k=struct.unpack_from('>2I',block,i);i+=8;key=names[k:names.index(0,k)].decode();i=(i+length+3)&~3;path='/'.join(stack) or '/'
            if (path,key) in changes:
                out+=prop(key,changes[path,key]);done.add((path,key));continue
        elif tok not in (4,9): raise ValueError('bad token')
        out+=block[start:i]
    check(done==set(changes),'incomplete transform')
    delta=len(out)-len(block);result=bytearray(data[:h[2]]+out+data[h[2]+h[9]:]);h[1]+=delta;h[3]+=delta;h[9]+=delta;struct.pack_into('>10I',result,0,*h)
    result=bytes(result);_,actual,_,_=parse(result)
    for (path,key),value in changes.items(): n[path][key]=value
    check(actual==n,'unexpected semantic change')
    return result,{'input_sha256':PINS[0],'output_sha256':sha(result),'changed_properties':len(changes),'delta_bytes':delta,'changes':[{'node':p,'property':k,'new_hex':v.hex()} for (p,k),v in changes.items()],'preserved_rtc_nvmem':True,'preserved_sd_card_gpio18':True,'preserved_sd_vmch':True,'root_gic_parent_unchanged':True,'driver_activation_verified':False,'hardware_verified':False,'flashable':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('input','stock','sysirq','gic','output','report'):p.add_argument(name,type=Path)
    a=p.parse_args(); data,report=transform(*(getattr(a,name).read_bytes() for name in ('input','stock','sysirq','gic')));a.output.write_bytes(data);a.report.write_text(json.dumps(report,indent=2)+'\n')

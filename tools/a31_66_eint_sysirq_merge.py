#!/usr/bin/env python3
"""Restore stock A31 EINT parent and native three-cell SYSIRQ specifier offline."""
import argparse, hashlib, json, struct
from pathlib import Path
from a31_66_rtc_dedup import parse, check, cell

PINS = ('32b59b2e22e13751c6632918a757107b3965360467f20120a14d27133db3ed98',
        '2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8',
        '5c58b3c60343e5ca43e65944c43aba41c8ca871e9b155d765d25d05adf6be5b8')
P = '/pinctrl'
S = '/intpol-controller@0'
G = '/interrupt-controller'

def sha(b): return hashlib.sha256(b).hexdigest()
def cells(*v): return b''.join(map(cell,v))

def transform(data, stock, native):
    check(tuple(map(sha,(data,stock,native))) == PINS, 'unreviewed inputs')
    h,n,_,names = parse(data); _,s,_,_ = parse(stock)
    check(n['/']['compatible'] == b'samsung,a31\0mediatek,MT6768\0', 'wrong board')
    check(n[P]['compatible'] == s[P]['compatible'] == b'mediatek,mt6768-pinctrl\0', 'wrong EINT controller')
    check(n[S]['compatible'] == s[S]['compatible'] == b'mediatek,mt6577-sysirq\0', 'wrong SYSIRQ')
    check(s[P].get('interrupt-parent',s['/']['interrupt-parent']) == s[S]['phandle'], 'stock parent differs')
    check(n[S]['interrupt-parent'] == n[G]['phandle'] == n[P]['interrupt-parent'] == cell(1), 'candidate parent differs')
    check(n[S]['phandle'] == cell(0xb6) and n[S]['#interrupt-cells'] == s[S]['#interrupt-cells'] == cell(3), 'SYSIRQ cells differ')
    check(n[S]['reg'] == s[S]['reg'] == struct.pack('>QQ',0x0c53a650,0x50), 'SYSIRQ range differs')
    check(s[P]['interrupts'] == cells(0,186,4) and n[P]['interrupts'] == cells(0,186,4,0), 'EINT specifier differs')
    check(186 < 0x50 * 8, 'EINT outside SYSIRQ range')
    check(n[P]['#interrupt-cells'] == cell(2), 'native child EINT binding differs')
    for frag in (b'fwspec->param_count != 3', b'irq_domain_alloc_irqs_parent', b'IRQ_TYPE_LEVEL_LOW',b'IRQ_TYPE_LEVEL_HIGH'):
        check(frag in native, 'native SYSIRQ binding changed')
    edits = {'interrupts':s[P]['interrupts'], 'interrupt-parent':n[S]['phandle']}
    block = data[h[2]:h[2]+h[9]]; out=bytearray(); stack=[]; done=set(); i=0
    while i < len(block):
        start=i; tok,=struct.unpack_from('>I',block,i); i+=4
        if tok==1:
            end=block.index(0,i); stack.append(block[i:end].decode()); i=(end+4)&~3
        elif tok==2:
            stack.pop()
        elif tok==3:
            length,k=struct.unpack_from('>2I',block,i); i+=8
            key=names[k:names.index(0,k)].decode(); i=(i+length+3)&~3
            if '/'.join(stack)==P and key in edits:
                val=edits[key]; out+=cells(3,len(val),k)+val; done.add(key); continue
        elif tok not in (4,9): raise ValueError('bad FDT token')
        out+=block[start:i]
    check(done==set(edits), 'missing EINT property')
    delta=len(out)-len(block); result=bytearray(data[:h[2]]+out+data[h[2]+h[9]:])
    h[1]+=delta; h[3]+=delta; h[9]+=delta; struct.pack_into('>10I',result,0,*h); result=bytes(result)
    _,actual,_,_=parse(result); n[P].update(edits)
    check(actual==n and delta==-4, 'unexpected semantic mutation')
    return result, {'input_sha256':PINS[0],'stock_dtb_sha256':PINS[1],'native_sysirq_sha256':PINS[2],
        'output_sha256':sha(result),'changed_properties':2,'delta_bytes':delta,
        'parent_before':'GICv3','parent_after':'SYSIRQ','spi':186,'trigger_flags':4,
        'child_interrupt_cells':2,'root_parent_unchanged':True,'hardware_verified':False,'flashable':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('input','stock','native','output','report'):p.add_argument(k,type=Path)
    a=p.parse_args(); result,report=transform(a.input.read_bytes(),a.stock.read_bytes(),a.native.read_bytes())
    a.output.write_bytes(result);a.report.write_text(json.dumps(report,indent=2)+'\n')

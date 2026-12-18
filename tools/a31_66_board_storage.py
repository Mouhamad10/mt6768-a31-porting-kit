#!/usr/bin/env python3
"""Produce an offline SD card-detect DT correction using exact working A315F evidence."""
import argparse, hashlib, json, struct
from pathlib import Path

BOOT_PIN = '015e1261036d62db53c3544541b795d30e0ecc20cb80e9998ca5dfd5bc15c7be'
WORKING_PIN = '2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8'
CANDIDATE_PIN = 'e3f65dc787464707cf980e2e56663960536c58c7eda742a7664e7922114fc033'

def sha(b): return hashlib.sha256(b).hexdigest()
def require(ok, msg):
    if not ok: raise ValueError(msg)
def cells(*values): return struct.pack('>'+'I'*len(values), *values)

def parse(blob):
    magic,total,off,strings,_,version,_,_,strsize,ssize=struct.unpack_from('>10I',blob)
    require(magic==0xd00dfeed and total<=len(blob) and version>=17 and off+ssize<=total and strings+strsize<=total,'bad FDT')
    block=blob[off:off+ssize]; names=blob[strings:strings+strsize]
    nodes={}; positions={}; stack=[]; i=0
    while i+4<=len(block):
        token,=struct.unpack_from('>I',block,i); i+=4
        if token==1:
            end=block.index(0,i); stack.append(block[i:end].decode()); i=(end+4)&~3
            path='/'.join(stack) or '/'; require(path not in nodes,'duplicate node'); nodes[path]={}
        elif token==2:
            require(bool(stack),'bad end node'); stack.pop()
        elif token==3:
            length,nameoff=struct.unpack_from('>2I',block,i); i+=8
            require(bool(stack) and i+length<=len(block) and nameoff<len(names),'bad property')
            end=names.index(0,nameoff); key=names[nameoff:end].decode(); path='/'.join(stack) or '/'
            require(key not in nodes[path],'duplicate property'); nodes[path][key]=block[i:i+length]; positions[path,key]=off+i; i=(i+length+3)&~3
        elif token==4: pass
        elif token==9:
            require(not stack,'unbalanced tree'); return nodes,positions
        else: raise ValueError('bad token')
    raise ValueError('missing FDT_END')

def run(boot, candidate):
    require(sha(boot)==BOOT_PIN and sha(candidate)==CANDIDATE_PIN,'unpinned input')
    offset=0x11af840; size=struct.unpack_from('>I',boot,offset+4)[0]; working=boot[offset:offset+size]
    require(sha(working)==WORKING_PIN,'working DT hash mismatch')
    w,_=parse(working); c,pos=parse(candidate)
    old='/msdc@11240000'; new='/mmc@11240000'; insert='/pinctrl/mmc1default/pins_insert'
    require(w[old]['cd-gpios']==cells(0x1e,18,0) and w['/pinctrl']['phandle']==cells(0x1e),'working card detect changed')
    require(c[new]['cd-gpios']==cells(0x31,9,0) and c['/pinctrl']['phandle']==cells(0x31),'candidate card detect changed')
    require(w['/pinctrl']['#gpio-cells']==c['/pinctrl']['#gpio-cells']==cells(2),'GPIO cell contract differs')
    require(c[insert]['pinmux']==cells(18<<8) and 'input-enable' in c[insert],'candidate pinctrl does not configure GPIO18')
    require(c[new]['pinctrl-0']==c['/pinctrl/mmc1default']['phandle'],'wrong pinctrl state')
    off=pos[new,'cd-gpios']+4; result=bytearray(candidate); result[off:off+4]=cells(18); result=bytes(result)
    parsed,_=parse(result); c[new]['cd-gpios']=cells(0x31,18,0)
    require(parsed==c and len(result)==len(candidate),'unexpected DT change')
    require(sum(a!=b for a,b in zip(result,candidate))==1,'unexpected binary change')
    return result, {'working_boot_sha256':BOOT_PIN,'working_dtb_sha256':WORKING_PIN,'candidate_dtb_sha256':CANDIDATE_PIN,'corrected_dtb_sha256':sha(result),'working_node_count':len(w),'candidate_node_count':len(c),'changed_property':new+'/cd-gpios','before_gpio':9,'after_gpio':18,'byte_offset':off+3,'changed_bytes':1,'candidate_pinctrl_gpio':18,'remaining_blockers':['Both native MMC and PWRAP compatible matches absent','Working SD vmmc uses ldo_vmch; candidate uses VMCH_EINT_LOW','Working MSDC IRQ flags 8 vs candidate 4; do not copy blindly','Working MSDC register windows differ from candidate; additional top tuning MMIO requires review','Native MMC requests crypto but candidate says crypto_clk; no automatic crypto activation','Physical test not performed'],'flashable':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('boot','candidate','output','report'): p.add_argument(name,type=Path)
    a=p.parse_args(); result,report=run(a.boot.read_bytes(),a.candidate.read_bytes()); a.output.write_bytes(result); a.report.write_text(json.dumps(report,indent=2)+'\n')

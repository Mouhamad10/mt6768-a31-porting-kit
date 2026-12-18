#!/usr/bin/env python3
"""Use stock A315F evidence to give the native MMC host exclusive TOP DT ownership."""
import argparse, hashlib, json, struct
from pathlib import Path

BOOT_PIN = '015e1261036d62db53c3544541b795d30e0ecc20cb80e9998ca5dfd5bc15c7be'
STOCK_PIN = '2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8'
CANDIDATE_PINS = {'b8acbdb858546660f07cfc7fae8b93b4f3e6327faeed15a7eb49c9d0a92f940a',
                  '3c014df55551605aa4617b6d840584f042d66125d16cf562c20245e0b5943636',
                  '924ca16a638c8aef09050199205999c6f2d8393ff51e1d60ce517e3c211e389d'}

def sha(b): return hashlib.sha256(b).hexdigest()
def require(ok, msg):
    if not ok: raise ValueError(msg)
def cells(*values): return struct.pack('>'+'I'*len(values),*values)

def parse(blob):
    magic,total,off,strings,_,version,_,_,strsize,ssize=struct.unpack_from('>10I',blob)
    require(magic==0xd00dfeed and total<=len(blob) and version>=17 and off+ssize<=total and strings+strsize<=total,'bad FDT')
    block=blob[off:off+ssize]; names=blob[strings:strings+strsize]
    nodes={}; ends={}; stack=[]; i=0
    while i+4<=len(block):
        token,=struct.unpack_from('>I',block,i); i+=4
        if token==1:
            end=block.index(0,i); stack.append(block[i:end].decode()); i=(end+4)&~3
            path='/'.join(stack) or '/'; require(path not in nodes,'duplicate node'); nodes[path]={}
        elif token==2:
            require(bool(stack),'bad end node'); ends['/'.join(stack) or '/']=off+i-4; stack.pop()
        elif token==3:
            length,nameoff=struct.unpack_from('>2I',block,i); i+=8
            require(bool(stack) and i+length<=len(block) and nameoff<len(names),'bad property')
            end=names.index(0,nameoff); key=names[nameoff:end].decode(); path='/'.join(stack) or '/'
            require(key not in nodes[path],'duplicate property'); nodes[path][key]=block[i:i+length]; i=(i+length+3)&~3
        elif token==4: pass
        elif token==9:
            require(not stack,'unbalanced tree'); return nodes,ends
        else: raise ValueError('bad token')
    raise ValueError('missing FDT_END')

def run(boot,candidate):
    require(sha(boot)==BOOT_PIN and sha(candidate) in CANDIDATE_PINS,'unpinned input')
    offset=0x11af840; size=struct.unpack_from('>I',boot,offset+4)[0]; stock=boot[offset:offset+size]
    require(sha(stock)==STOCK_PIN,'stock DT hash mismatch')
    w,_=parse(stock); c,ends=parse(candidate)
    h=list(struct.unpack_from('>10I',candidate))
    require(h[1]==len(candidate) and h[2]+h[9]==h[3] and h[3]+h[8]==len(candidate),'unexpected FDT block layout')
    strings=candidate[h[3]:h[3]+h[8]]
    nameoff=strings.index(b'status\0')
    val=b'disabled\0'; prop=cells(3,len(val),nameoff)+val+b'\0'*((-len(val))%4)
    inserts=[]; changed=[]
    for idx,base,top in [(0,0x11230000,0x11cd0000),(1,0x11240000,0x11c90000)]:
        path=f'/msdc{idx}_top@{top:x}'; old=f'/msdc@{base:x}'; host=f'/mmc@{base:x}'
        main=cells(0,base,0,0x10000); window=cells(0,top,0,0x1000)
        require(w[old]['reg']==main and w[path]['reg']==window and c[host]['reg']==main+window,'TOP window differs from stock')
        require(w[path]['compatible']==c[path]['compatible']==f'mediatek,msdc{idx}_top'.encode()+b'\0','TOP compatible differs')
        require(c[host]['compatible']==b'mediatek,mt6768-mmc\0','native compatible changed')
        require(set(c[path])=={'compatible','reg'},'standalone node has additional properties')
        require(not any(k.startswith(path+'/') for k in c),'standalone node has children')
        require(not any(path.encode()+b'\0' in v for p in c.values() for v in p.values()),'standalone node referenced by path')
        inserts.append(ends[path]); c[path]['status']=val
        changed.append({'host':host,'standalone_node':path,'register_base':hex(top),'size':0x1000,'owner':'native host resource 1','status':'disabled'})
    result=bytearray(candidate)
    for offset in sorted(inserts,reverse=True): result[offset:offset]=prop
    delta=len(prop)*len(inserts); h[1]+=delta; h[3]+=delta; h[9]+=delta
    result[:40]=struct.pack('>10I',*h); result=bytes(result)
    actual,_=parse(result)
    require(actual==c,'unintended FDT change')
    return result,{'stock_dtb_sha256':STOCK_PIN,'input_sha256':sha(candidate),'output_sha256':sha(result),
        'changes':changed,'properties_changed':2,'byte_growth':delta,'hardware_verified':False,'flashable':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('boot','candidate','output','report'): p.add_argument(arg,type=Path)
    a=p.parse_args(); result,report=run(a.boot.read_bytes(),a.candidate.read_bytes()); a.output.write_bytes(result); a.report.write_text(json.dumps(report,indent=2)+'\n')

#!/usr/bin/env python3
"""Audit root and identity-mapped SoC MMIO ranges; never activate providers."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

DT_PIN = 'e3f65dc787464707cf980e2e56663960536c58c7eda742a7664e7922114fc033'
PROVIDERS = {
    'mediatek,topckgen':0x10000000, 'mediatek,infracfg_ao':0x10001000,
    'mediatek,apmixed':0x1000c000, 'mediatek,pericfg':0x10003000,
    'mediatek,audio':0x11220000, 'mediatek,mfgcfg':0x13000000,
    'mediatek,mmsys_config':0x14000000, 'mediatek,mt6768-imgsys':0x15020000,
    'mediatek,vdec_gcon':0x16000000, 'mediatek,venc_gcon':0x17000000,
    'mediatek,mt6768-gceclk':0x10238000, 'mediatek,mt6768-camsys':0x1a000000,
    **{f'mediatek,mipi_rx_ana_csi{i}{s}':0x11c10000+(2*i+j)*0x1000
       for i in range(3) for j,s in enumerate('ab')},
}


def parse(blob):
    magic,total,off,strings,_,version,last,_,strsize,ssize=struct.unpack_from('>10I',blob)
    if magic!=0xd00dfeed or total>len(blob) or version<17 or last>17 or off+ssize>total or strings+strsize>total:
        raise ValueError('invalid FDT header')
    block=blob[off:off+ssize]; names=blob[strings:strings+strsize]
    nodes={}; stack=[]; i=0
    while i+4<=len(block):
        token,=struct.unpack_from('>I',block,i); i+=4
        if token==1:
            end=block.index(0,i); name=block[i:end].decode(); i=(end+4)&~3
            stack.append(name); path='/'.join(stack) or '/'
            if path in nodes: raise ValueError('duplicate node '+path)
            nodes[path]={}
        elif token==2:
            if not stack: raise ValueError('unbalanced tree')
            stack.pop()
        elif token==3:
            length,nameoff=struct.unpack_from('>2I',block,i); i+=8
            if not stack or i+length>len(block) or nameoff>=len(names): raise ValueError('invalid property')
            end=names.index(0,nameoff); name=names[nameoff:end].decode()
            path='/'.join(stack) or '/'
            if name in nodes[path]: raise ValueError('duplicate property')
            nodes[path][name]=block[i:i+length]; i=(i+length+3)&~3
        elif token==4: pass
        elif token==9:
            if stack: raise ValueError('unclosed node')
            return nodes
        else: raise ValueError('invalid FDT token')
    raise ValueError('missing FDT_END')


def strings(v):
    return v.rstrip(b'\0').decode().split('\0') if v else []


def ranges(v):
    if len(v)%16: raise ValueError('expected two address and two size cells')
    return [(a,n) for a,n in struct.iter_unpack('>QQ',v) if n]


def audit(blob, expected_sha256=DT_PIN):
    if hashlib.sha256(blob).hexdigest()!=expected_sha256: raise ValueError('unexpected DTB')
    nodes=parse(blob)
    root=nodes['/']
    if root.get('#address-cells')!=b'\0\0\0\2' or root.get('#size-cells')!=b'\0\0\0\2':
        raise ValueError('unreviewed root cell sizes')
    active={}
    for path,p in nodes.items():
        if path=='/' or path.count('/')!=1 or 'reg' not in p: continue
        if strings(p.get('status',b'okay\0')) not in (['okay'],['ok']): continue
        active[path]=(p,ranges(p['reg']))
    # /soc has an explicit empty ranges property: addresses are identity
    # translated. Do not silently treat other child buses as physical MMIO.
    soc=nodes.get('/soc',{})
    if (soc.get('ranges')!=b'' or soc.get('#address-cells')!=b'\0\0\0\2'
            or soc.get('#size-cells')!=b'\0\0\0\2'
            or 'simple-bus' not in strings(soc.get('compatible',b''))
            or strings(soc.get('status',b'okay\0')) not in (['okay'],['ok'])):
        raise ValueError('unreviewed SoC bus translation')
    children={}
    for path,p in nodes.items():
        if not path.startswith('/soc/') or path.count('/')!=2 or 'reg' not in p:
            continue
        if strings(p.get('status',b'okay\0')) not in (['okay'],['ok']):
            continue
        children[path]=(p,ranges(p['reg']))
    results={}
    for compatible,base in PROVIDERS.items():
        matches=[(path,p,r) for path,(p,r) in active.items() if compatible in strings(p.get('compatible',b''))]
        if len(matches)!=1: raise ValueError('ambiguous provider '+compatible)
        path,p,rs=matches[0]
        if not rs or rs[0][0]!=base or p.get('#clock-cells')!=b'\0\0\0\1' or 'syscon' not in strings(p['compatible']):
            raise ValueError('unexpected provider identity '+path)
        shared=[]
        for other,(q,rr) in active.items():
            if other==path: continue
            intersections=sorted({(max(a,b),min(a+n,b+m)) for a,n in rs for b,m in rr if max(a,b)<min(a+n,b+m)})
            if intersections: shared.append({'node':other,'compatible':strings(q.get('compatible',b'')),
                'ranges':[{'start':hex(a),'end_exclusive':hex(b)} for a,b in intersections]})
        nested=[]
        for other,(q,rr) in children.items():
            intersections=sorted({(max(a,b),min(a+n,b+m)) for a,n in rs for b,m in rr if max(a,b)<min(a+n,b+m)})
            if intersections:
                nested.append({'node':other,'compatible':strings(q.get('compatible',b'')),
                    'ranges':[{'start':hex(a),'end_exclusive':hex(b)} for a,b in intersections]})
        results[path]={'compatible':compatible,'register_windows':[{'base':hex(a),'size':hex(n)} for a,n in rs],
                       'shared_root_windows':shared,'shared_soc_windows':nested,'ownership_verified':False}
    clear=sorted(k for k,v in results.items() if not v['shared_root_windows'])
    clear_all=sorted(k for k,v in results.items() if not v['shared_root_windows'] and not v['shared_soc_windows'])
    return {'scope':'enabled root and direct children of identity-mapped /soc; other bus translations not audited',
            'no_root_or_soc_overlap':clear_all,
            'shared_root_or_soc_count':len(results)-len(clear_all),
            'provider_count':len(results),'no_root_overlap':clear,'shared_root_windows_count':len(results)-len(clear),
            'providers':results,'hardware_verified':False,'registration_allowed':False,
            'note':'A shared range is not itself a bug; verify shared syscon, locking and driver ownership before binding.'}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('dtb',type=Path); p.add_argument('report',type=Path); a=p.parse_args()
    a.report.write_text(json.dumps(audit(a.dtb.read_bytes()),indent=2)+'\n')

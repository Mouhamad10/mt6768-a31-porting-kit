#!/usr/bin/env python3
"""Disable only the duplicate legacy MT6358 RTC node in an offline A31 DT candidate."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

PIN = 'b8acbdb858546660f07cfc7fae8b93b4f3e6327faeed15a7eb49c9d0a92f940a'
PMIC = '/pwrap@1000d000/mt6358-pmic'
KEEP = PMIC + '/mt6358rtc'
LEGACY = PMIC + '/mt6358_rtc'

def check(ok, message):
    if not ok:
        raise ValueError(message)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def cell(n):
    return struct.pack('>I', n)

def parse(data):
    h = list(struct.unpack_from('>10I', data))
    magic, total, off, strings, reserve, version, _, _, ss, bs = h
    check(magic == 0xd00dfeed and version == 17 and total == len(data), 'bad FDT header')
    check(40 <= reserve < off and off + bs <= strings and strings + ss <= total, 'bad FDT layout')
    block = data[off:off+bs]; names = data[strings:strings+ss]
    nodes = {}; ends = {}; stack = []; i = 0
    while i+4 <= len(block):
        tok, = struct.unpack_from('>I', block, i); i += 4
        if tok == 1:
            end = block.index(0, i); stack.append(block[i:end].decode()); i = (end+4)&~3
            path = '/'.join(stack) or '/'
            check(path not in nodes, 'duplicate node'); nodes[path] = {}
        elif tok == 2:
            check(bool(stack), 'unbalanced node'); ends['/'.join(stack) or '/'] = off+i-4; stack.pop()
        elif tok == 3:
            check(bool(stack) and i+8 <= len(block), 'bad property header')
            n,k = struct.unpack_from('>2I',block,i); i += 8
            check(k < len(names) and i+n <= len(block), 'bad property range')
            key = names[k:names.index(0,k)].decode(); p = nodes['/'.join(stack) or '/']
            check(key not in p, 'duplicate property'); p[key] = block[i:i+n]; i = (i+n+3)&~3
        elif tok == 4:
            pass
        elif tok == 9:
            check(not stack, 'unclosed node'); return h,nodes,ends,names
        else:
            raise ValueError('bad FDT token')
    raise ValueError('missing FDT_END')

def transform(data):
    check(digest(data) == PIN, 'unsupported input; re-audit before adapting')
    h,nodes,ends,names = parse(data)
    compat = b'mediatek,mt6358-rtc\0'
    matches = [p for p,v in nodes.items() if p.rpartition('/')[0] == PMIC and v.get('compatible') == compat]
    check(matches == [KEEP, LEGACY], 'unexpected RTC topology')
    check('status' not in nodes[KEEP] and 'status' not in nodes[LEGACY], 'unexpected RTC status')
    check(nodes[PMIC]['compatible'] == b'mediatek,mt6358\0', 'wrong PMIC')
    check(nodes[KEEP]['phandle'] == cell(0xc9) and nodes[LEGACY]['phandle'] == cell(0xf3), 'unexpected RTC identities')
    gauge = nodes[PMIC+'/mtk_gauge']
    check(gauge['nvmem-cells'] == cell(0x35)+cell(0x36), 'unexpected gauge references')
    for suffix,handle,offset in [('fg_init',0x35,0),('fg_soc',0x36,1),('ext_32k',0xca,2)]:
        p = nodes[KEEP+'/'+suffix]
        check(p['phandle'] == cell(handle) and p['reg'] == cell(offset)+cell(1), 'unexpected RTC NVMEM cell')
    check(not any(p.startswith(LEGACY+'/') for p in nodes), 'legacy RTC has children')
    # Reject any other aligned literal of the legacy phandle, except the two
    # exact GIC SPI 243 tuples (interrupt numbers, not phandle references).
    for path, props in nodes.items():
        for key,val in props.items():
            if any(val[i:i+4] == cell(0xf3) for i in range(0,len(val)-3,4)):
                allowed = ((path,key,val) == (LEGACY,'phandle',cell(0xf3)) or
                    (path in ('/vcodec_enc@17000000','/venc@17020000') and key == 'interrupts' and val == cell(0)+cell(243)+cell(4)+cell(0)))
                check(allowed, 'unreviewed legacy phandle literal: '+path+'/'+key)
    # The two interrupt tuples must really inherit or name the known GIC parent.
    handles = {p['phandle']:n for n,p in nodes.items() if 'phandle' in p}
    for name in ('/vcodec_enc@17000000','/venc@17020000'):
        parent = nodes[name].get('interrupt-parent',nodes['/'].get('interrupt-parent'))
        check(parent in handles and b'arm,gic-v3\0' in nodes[handles[parent]].get('compatible',b''), 'unreviewed interrupt parent')
    key = names.index(b'status\0')
    value = b'disabled\0'; prop = cell(3)+cell(len(value))+cell(key)+value+b'\0'*((-len(value))%4)
    off = ends[LEGACY]; new = bytearray(data[:off]+prop+data[off:]); h[1] += len(prop); h[3] += len(prop); h[9] += len(prop)
    struct.pack_into('>10I',new,0,*h); result=bytes(new)
    _,parsed,_,_ = parse(result); nodes[LEGACY]['status']=value
    check(parsed == nodes,'unexpected semantic change')
    check(len(result)-len(data)==24,'unexpected size delta')
    report = {'input_sha256':PIN,'output_sha256':digest(result),'changed_property':LEGACY+'/status','before':'absent (available)','after':'disabled','retained_rtc':KEEP,'retained_nvmem_phandles':[0x35,0x36,0xca],'changed_properties':1,'delta_bytes':len(prop),'native_rtc_nvmem_binding_verified':False,'mfd_selection_verified':False,'hardware_verified':False,'flashable':False}
    return result,report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('input','output','report'): p.add_argument(name,type=Path)
    a=p.parse_args(); data,report=transform(a.input.read_bytes()); a.output.write_bytes(data); a.report.write_text(json.dumps(report,indent=2)+'\n')

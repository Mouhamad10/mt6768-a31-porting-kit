#!/usr/bin/env python3
"""Compare A31 pinctrl aliases and virtual GPIO evidence; never activate hardware."""
import argparse, hashlib, json, re, struct
from pathlib import Path
from a31_66_rtc_dedup import parse, check, cell

BOOT='015e1261036d62db53c3544541b795d30e0ecc20cb80e9998ca5dfd5bc15c7be'
STOCK='2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8'
DT='2f02c4e901a07244194735f0c921679cf03577e5ae23005bb72adddc889a9c52'
PINS='30403d619570609257bc1dc35de8f5774fa25504a5a617bd6f5fd8827e975643'

def sha(b): return hashlib.sha256(b).hexdigest()
def windows(p): return list(struct.iter_unpack('>QQ',p['reg']))
def refs(nodes, path, handle):
    return sorted((p,k) for p,v in nodes.items() for k,b in v.items()
                  if (p,k)!=(path,'phandle') and any(b[i:i+4]==handle for i in range(0,len(b)-3,4)))

def audit(boot,dt,pins):
    check(sha(boot)==BOOT and sha(dt)==DT,'unexpected inputs')
    check(sha(pins)==PINS,'unexpected stock pin source')
    k,r=struct.unpack_from('<I',boot,8)[0],struct.unpack_from('<I',boot,16)[0]
    offset=2048+((k+2047)//2048)*2048+((r+2047)//2048)*2048
    stock=boot[offset+64:offset+64+99239]
    check(sha(stock)==STOCK,'unexpected stock DTB')
    _,s,_,_=parse(stock); _,n,_,_=parse(dt)
    for p in ('/','/soc'):
        check(n[p]['#address-cells']==n[p]['#size-cells']==cell(2),'unexpected geometry')
    check(n['/soc']['ranges']==b'','nonidentity soc')
    p='/pinctrl'; regs=windows(n[p]); check(len(regs)==10,'expected ten resources')
    check(struct.unpack('>4I',n[p]['gpio-ranges'])[1:]==struct.unpack('>4I',s[p]['gpio-ranges'])[1:]==(0,0,186),'stock GPIO range differs')
    source=pins.decode(); virtual=[]
    for match in re.finditer(r'MTK_PIN\(\s*(\d+),\s*"GPIO\d+",\s*MTK_EINT_FUNCTION\(0,\s*(\d+)\),\s*DRV_GRP\d+,\s*MTK_FUNCTION\(0, NULL\)\s*\)',source):
        virtual.append([int(x) for x in match.groups()])
    check(virtual==[[180,144],[181,145],[182,147],[183,148],[184,149],[185,150],[186,151]],'unexpected virtual pin map')
    aliases=[]
    for path,v in n.items():
        if path==p or not (path.count('/')==1 or path.startswith('/soc/') and path.count('/')==2): continue
        if not v.get('reg') or len(v['reg'])%16: continue
        if v.get('status',b'okay\0') not in (b'okay\0',b'ok\0'): continue
        for a,z in windows(v):
            if not any(z and a<b+l and b<a+z for b,l in regs): continue
            old=s.get(path); handle=v.get('phandle')
            aliases.append({'path':path,'base':hex(a),'size':z,'present_in_stock':old is not None,'exact_stock_node':old==v,'compatible':v['compatible'].decode().split('\0')[:-1],'literal_phandle_occurrences':refs(n,path,handle) if handle else []})
    check(len(aliases)==15,'unexpected overlap count')
    gpio=n['/gpio@10005000']; scp=n['/scp_dvfs']; oldscp=s['/scp_dvfs']
    check(scp['gpio']==gpio['phandle']+cell(1) and 'gpio' not in oldscp,'unexpected SCP GPIO dependency')
    check(scp['gpio-feature']==b'gpio-mode\0' and scp['gpio-mode-reg']==b''.join(map(cell,(0x430,7,8,1))),'unexpected SCP GPIO feature')
    return {'stock_boot_sha256':BOOT,'candidate_dtb_sha256':DT,'stock_pin_source_sha256':PINS,'pinctrl_windows':len(regs),'enabled_overlaps':aliases,'exact_stock_aliases':sum(a['exact_stock_node'] for a in aliases),'donor_only_aliases':sum(not a['present_in_stock'] for a in aliases),'gpio_range_count':186,'virtual_gpio_to_eint':virtual,'scp_gpio_reference_present_only_in_candidate':True,'scp_gpio_mode_register_offset':'0x430','interpretation':'DT overlaps do not prove simultaneous resource reservation. Literal cells may be non-reference numeric data. Virtual IRQ descriptors do not justify increasing the stock GPIO range. Source consumer and runtime ownership review required.','dt_changed':False,'registration_allowed':False,'hardware_verified':False,'flashable':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('boot','dt','pins','report'): p.add_argument(k,type=Path)
    a=p.parse_args(); a.report.write_text(json.dumps(audit(a.boot.read_bytes(),a.dt.read_bytes(),a.pins.read_bytes()),indent=2)+'\n')

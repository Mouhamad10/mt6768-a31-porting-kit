#!/usr/bin/env python3
"""A31 exact DT fixed-reservation restoration and offline ARM64 load-layout gate.

No boot image is emitted. The stock header is evidence, not a guarantee of the
bootloader's final relocation address. Never change that address automatically.
"""
import argparse
import gzip
import hashlib
import json
import struct
from pathlib import Path
from a31_66_rtc_dedup import parse, check, cell

STOCK_BOOT = '015e1261036d62db53c3544541b795d30e0ecc20cb80e9998ca5dfd5bc15c7be'
STOCK_DT = '2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8'
CANDIDATE_DT = 'c903decf3a0c018639d395fc028c91b88792347cf24bc38879e7885ea5ba2b77'
RESERVED = '/reserved-memory'
CCCI = RESERVED + '/cccimdee-reserved-memory@0x4AE3E000'
ALIGN = 2 * 1024 * 1024
PARTITION = 32 * 1024 * 1024

def sha(data): return hashlib.sha256(data).hexdigest()
def overlap(a, size, b, length): return a < b+length and b < a+size

def memory(nodes):
    check(nodes['/']['#address-cells'] == nodes['/']['#size-cells'] == cell(2), 'unexpected root geometry')
    check(nodes[RESERVED]['#address-cells'] == nodes[RESERVED]['#size-cells'] == cell(2), 'unexpected reservation geometry')
    check(nodes[RESERVED]['ranges'] == b'', 'nonidentity reserved memory')
    regions=[]; fixed=[]; dynamic=[]
    for path,p in nodes.items():
        if p.get('status',b'okay\0') not in (b'okay\0',b'ok\0'): continue
        if p.get('device_type')==b'memory\0':
            regions += list(struct.iter_unpack('>QQ', p['reg']))
        if path.startswith(RESERVED+'/') and path.count('/')==2:
            if 'reg' in p:
                fixed += [(path,a,s) for a,s in struct.iter_unpack('>QQ',p['reg'])]
            else:
                dynamic.append(path)
    check(regions and all(s>0 for _,s in regions), 'missing usable RAM')
    for path,a,s in fixed:
        check(s>0 and any(a>=b and a+s<=b+l for b,l in regions), 'reservation outside DT RAM: '+path)
    for i,(p,a,s) in enumerate(fixed):
        for q,b,l in fixed[i+1:]:
            check(not overlap(a,s,b,l), 'overlapping fixed reservations: '+p+' '+q)
    return regions,fixed,dynamic

def restore(data, stock):
    check(sha(data)==CANDIDATE_DT and sha(stock)==STOCK_DT, 'unreviewed DT inputs')
    h,n,ends,names=parse(data); sh,s,_,_=parse(stock)
    check(data[h[4]:h[2]]==stock[sh[4]:sh[2]]==bytes(16), 'FDT memreserve entries need separate audit')
    regions,fixed,dynamic=memory(n); stock_regions,old_fixed,_=memory(s)
    check(regions==stock_regions and CCCI not in n, 'unexpected memory or CCCI identity')
    p=s[CCCI]; check(p=={'compatible':b'mediatek,ccci-md-ee-dump\0','reg':struct.pack('>QQ',0x4ae3e000,0x1c2000)}, 'unexpected stock CCCI reservation')
    check(not any(k.startswith(CCCI+'/') for k in s), 'stock CCCI has children')
    # Reserve exact stock bytes only; no relocation or modem activation.
    for path,a,size in fixed: check(not overlap(a,size,0x4ae3e000,0x1c2000), 'CCCI overlaps '+path)
    def pad(value): return value+bytes((-len(value))%4)
    def prop(key,val):
        name=key.encode()+b'\0'; off=names.index(name)
        check(off==0 or names[off-1]==0, 'ambiguous FDT property name')
        return cell(3)+cell(len(val))+cell(off)+pad(val)
    new_node=cell(1)+pad(CCCI.rsplit('/',1)[-1].encode()+b'\0')+prop('compatible',p['compatible'])+prop('reg',p['reg'])+cell(2)
    off=ends[RESERVED]; result=bytearray(data[:off]+new_node+data[off:]); h[1]+=len(new_node); h[3]+=len(new_node); h[9]+=len(new_node)
    struct.pack_into('>10I',result,0,*h); result=bytes(result)
    _,actual,_,_=parse(result); n[CCCI]=p; check(actual==n,'unexpected DT mutation')
    new_regions,new_fixed,new_dynamic=memory(actual)
    check(new_regions==regions and new_dynamic==dynamic and len(new_fixed)==len(fixed)+1,'unintended reservation change')
    return result,{'input_sha256':CANDIDATE_DT,'stock_dtb_sha256':STOCK_DT,'output_sha256':sha(result),'added_node':CCCI,'reserved_base':hex(0x4ae3e000),'reserved_size':0x1c2000,'delta_bytes':len(new_node),'fixed_reservations_before':len(fixed),'fixed_reservations_after':len(new_fixed),'dynamic_reservations_unchanged':True,'hardware_verified':False,'flashable':False}

def arm64_header(image):
    check(len(image)>=64 and image[56:60]==b'ARMd','not ARM64 Image')
    text_offset,size,flags=struct.unpack_from('<QQQ',image,8)
    check(size>=len(image)>0 and text_offset<ALIGN and not flags&1,'unexpected ARM64 image geometry')
    return text_offset,size,flags

def aligned(addr,text_offset):
    return addr>=text_offset and (addr-text_offset)%ALIGN==0

def audit(boot,stock,dtb,image,compressed,btf):
    check(sha(boot)==STOCK_BOOT and sha(stock)==STOCK_DT,'unreviewed stock evidence')
    check(boot[:8]==b'ANDROID!' and struct.unpack_from('<III',boot,36)[:2]==(2048,2),'wrong boot envelope')
    check(boot[48:64].split(b'\0',1)[0]==b'SRPSL24A005','wrong board')
    ksize,kaddr,rsize,raddr,ssize,_,_,page=struct.unpack_from('<8I',boot,8)
    check(ssize==0 and struct.unpack_from('<I',boot,1632)[0]==0,'unexpected extra boot components')
    daddr=struct.unpack_from('<Q',boot,1652)[0]
    old=gzip.decompress(boot[page:page+ksize]); ro=page+((ksize+page-1)//page)*page
    ramdisk=boot[ro:ro+rsize]; ramdisk_size=len(gzip.decompress(ramdisk))
    old_text,old_size,old_flags=arm64_header(old); text,size,flags=arm64_header(image)
    check(gzip.decompress(compressed)==image,'compressed Image mismatch')
    # Actual linked BTF must be present in the loadable raw Image, exactly once.
    magic,version,_,header,to,tl,so,sl=struct.unpack_from('<HBBIIIII',btf)
    check(magic==0xeb9f and version==1 and header>=24 and tl>0 and sl>0 and header+to+tl<=len(btf) and header+so+sl<=len(btf),'bad BTF section')
    index=image.find(btf); check(index>=0 and image.find(btf,index+1)<0,'BTF not uniquely embedded in Image')
    _,nodes,_,_=parse(dtb); regions,fixed,dynamic=memory(nodes)
    loads=[('kernel_image_effective',kaddr,size),('ramdisk_compressed',raddr,rsize),('dt_table',daddr,len(dtb)+64)]
    for name,a,s in loads:
        check(any(a>=b and a+s<=b+l for b,l in regions),'load outside DT RAM: '+name)
        for p,b,l in fixed: check(not overlap(a,s,b,l),'load overlaps fixed reservation: '+name+' '+p)
    for i,(name,a,s) in enumerate(loads):
        for q,b,l in loads[i+1:]: check(not overlap(a,s,b,l),'load ranges overlap: '+name+' '+q)
    packed=page+sum(((x+page-1)//page)*page for x in (len(compressed),rsize,len(dtb)+64))
    check(packed<PARTITION,'compressed payload exceeds partition')
    return {'working_boot_sha256':STOCK_BOOT,'dtb_sha256':sha(dtb),'image_sha256':sha(image),'gzip_sha256':sha(compressed),'btf_sha256':sha(btf),'btf_bytes':len(btf),'btf_image_offset':index,'stock_kernel_addr':hex(kaddr),'stock_text_offset':hex(old_text),'stock_effective_image_bytes':old_size,'stock_header_alignment_ok':aligned(kaddr,old_text),'new_text_offset':hex(text),'new_effective_image_bytes':size,'new_raw_image_bytes':len(image),'new_flags':hex(flags),'new_header_alignment_ok':aligned(kaddr,text),'stock_ramdisk_addr':hex(raddr),'stock_ramdisk_compressed_bytes':rsize,'stock_ramdisk_uncompressed_bytes':ramdisk_size,'stock_dtb_addr':hex(daddr),'fixed_ranges_at_header_addresses_disjoint':True,'dynamic_reservations_not_resolved':dynamic,'packed_payload_size_estimate':packed,'partition_remaining_estimate':PARTITION-packed,'bootloader_final_relocation_verified':False,'boot_protocol_reference':'arm64 booting: text_offset from a 2 MiB aligned base; verify exact pinned source in CI','blocking_reason':'Stock header kernel_addr is not compatible with new text_offset unless the bootloader independently relocates the Image.' if not aligned(kaddr,text) else 'Physical boot and board driver validation remain open.','boot_image_emitted':False,'flashable':False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for x in ('candidate','stock_dtb','stock_boot','image','compressed','btf','output_dtb','report'): p.add_argument(x,type=Path)
    a=p.parse_args(); stock=a.stock_dtb.read_bytes(); dtb,restore_report=restore(a.candidate.read_bytes(),stock)
    report=audit(a.stock_boot.read_bytes(),stock,dtb,a.image.read_bytes(),a.compressed.read_bytes(),a.btf.read_bytes())
    a.output_dtb.write_bytes(dtb);a.report.write_text(json.dumps({'reservation_restore':restore_report,'boot_layout':report},indent=2)+'\n')
if __name__=='__main__': main()

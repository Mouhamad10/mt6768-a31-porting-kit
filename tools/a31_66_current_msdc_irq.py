#!/usr/bin/env python3
"""Restore the two stock-backed MSDC IRQ specifiers in the current A31 DT.
No global interrupt-parent or clock/PMIC approval changes.
"""
import argparse, hashlib, json, struct
from pathlib import Path
from a31_66_msdc_top_ownership import parse, cells, require

def sha(b): return hashlib.sha256(b).hexdigest()

def run(blob, evidence):
    require(sha(blob)==evidence["candidate_dtb_sha256"],"unexpected board revision")
    nodes,ends=parse(blob)
    root=nodes["/"]; sysirq=nodes["/intpol-controller@0"]; gic=nodes["/interrupt-controller"]
    require(sysirq["compatible"]==b"mediatek,mt6577-sysirq\0","SYSIRQ compatible")
    require(sysirq["reg"]==cells(*evidence["candidate"]["sysirq_register_cells"]),"SYSIRQ window")
    require(sysirq["#interrupt-cells"]==cells(3) and gic["#interrupt-cells"]==cells(4),"IRQ cell contract")
    require(sysirq["interrupt-parent"]==gic["phandle"]==root["interrupt-parent"],"IRQ topology")
    require(sysirq["phandle"]==cells(evidence["candidate"]["sysirq_phandle"]),"SYSIRQ phandle")
    require("samsung,a31-clock-ownership-reviewed" not in root,"clock gate unexpectedly changed")
    require("samsung,a31-pwrap-handoff-reviewed" not in nodes["/pwrap@1000d000"],"PMIC gate unexpectedly changed")
    h=list(struct.unpack_from(">10I",blob))
    require(h[1]==len(blob) and h[2]+h[9]==h[3] and h[3]+h[8]==len(blob),"unexpected FDT layout")
    names=blob[h[3]:h[3]+h[8]]
    def prop(name,val):
        i=names.index(name.encode()+b"\0")
        return cells(3,len(val),i)+val+b"\0"*((-len(val))%4)
    edits=[]; changes=[]
    for idx,base in enumerate((0x11230000,0x11240000)):
        path=f"/mmc@{base:x}"; p=nodes[path]; key=f"mmc{idx}_irq"
        before=evidence["candidate"][key]; after=evidence["stock_and_working"][key]
        require(p["compatible"]==b"mediatek,mt6768-mmc\0","MMC compatible")
        require(p["interrupts"]==cells(*before) and "interrupt-parent" not in p and "interrupts-extended" not in p,"MMC IRQ changed")
        name=path[1:].encode()+b"\0"; prefix=cells(1)+name+b"\0"*((-len(name))%4)
        start=blob.index(prefix,h[2],ends[path])
        old=prop("interrupts",p["interrupts"])
        segment=blob[start:ends[path]]
        require(segment.count(old)==1,"ambiguous IRQ property")
        new=prop("interrupts",cells(*after))+prop("interrupt-parent",sysirq["phandle"])
        edits.append((start+segment.index(old),old,new))
        p["interrupts"]=cells(*after);p["interrupt-parent"]=sysirq["phandle"]
        changes.append({"node":path,"before":before,"after":after,"parent":"/intpol-controller@0"})
    result=bytearray(blob);delta=0
    for at,old,new in sorted(edits,reverse=True):
        require(result[at:at+len(old)]==old,"unexpected bytes")
        result[at:at+len(old)]=new;delta+=len(new)-len(old)
    h[1]+=delta;h[3]+=delta;h[9]+=delta;result[:40]=struct.pack(">10I",*h)
    result=bytes(result);actual,_=parse(result)
    require(actual==nodes,"unintended node/property change")
    return result,{"input_sha256":sha(blob),"output_sha256":sha(result),"changes":changes,"properties_changed":4,"byte_growth":delta,"root_irq_parent_unchanged":True,"hardware_verified":False,"flashable":False}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("dtb","evidence","output","report"):p.add_argument(name,type=Path)
    a=p.parse_args();out,report=run(a.dtb.read_bytes(),json.loads(a.evidence.read_text()))
    a.output.write_bytes(out);a.report.write_text(json.dumps(report,indent=2)+"\n")

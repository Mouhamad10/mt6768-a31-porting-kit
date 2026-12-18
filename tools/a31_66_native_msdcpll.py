#!/usr/bin/env python3
"""Stage a source-supported MSDCPLL post-divider correction for compile review.

Both pinned trees name MSDCPLL_CON1 as 0x340, but both initializers use
MMPLL_CON1 (0x320) as pd_reg. The corrected descriptor is a hypothesis
supported by the register map and neighboring PLLs, NOT hardware validated.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from a31_66_native_clock_pll import PIN, STOCK_BLOB, pll_rows

C_PIN = "7cb233e8c2a0cd7e03d8113ef27e133682ef3362a58e941c5cef2a420d95fc08"
KEYS = ("id","name","reg","pwr_reg","en_mask","flags","pcwbits","pcwibits",
        "pd_reg","pd_shift","tuner_reg","tuner_en_reg","tuner_en_bit","pcw_reg","pcw_shift")


def register(source, name):
    values = re.findall(r"(?m)^#define\s+"+name+r"\s+\(apmixed_base\s*\+\s*(0x[0-9a-fA-F]+)\)",source)
    if len(values)!=1:
        raise ValueError("missing register "+name)
    return int(values[0],16)


def generate(donor,stock,candidate):
    if hashlib.sha256(donor).hexdigest()!=PIN or hashlib.sha256(candidate).hexdigest()!=C_PIN:
        raise ValueError("unreviewed input")
    if hashlib.sha1(b"blob "+str(len(stock)).encode()+b"\0"+stock).hexdigest()!=STOCK_BLOB:
        raise ValueError("unreviewed stock")
    sources=[donor.decode(),stock.decode()]
    rows=pll_rows(sources[0])
    if rows!=pll_rows(sources[1]) or len(rows)!=10:
        raise ValueError("PLL rows differ")
    row,=[dict(zip(KEYS,r)) for r in rows if r[0]=="CLK_APMIXED_MSDCPLL"]
    for s in sources:
        con=[register(s,"MSDCPLL_CON"+str(i)) for i in range(4)]
        if con != [0x33c,0x340,0x344,0x348] or register(s,"MMPLL_CON1")!=0x320:
            raise ValueError("unexpected register map")
        if [int(row[k],0) for k in ("reg","pcw_reg","pwr_reg")] != [con[0],con[1],con[3]]:
            raise ValueError("descriptor disagrees with register map")
    if int(row["pd_reg"],0)!=0x320 or row["pd_shift"]!="24":
        raise ValueError("unexpected original divider")
    peers=[dict(zip(KEYS,r)) for r in rows if r[0]!=row["id"] and r[6]=="22"]
    if len(peers)!=8 or any(int(p["pd_reg"],0)!=int(p["pcw_reg"],0) or int(p["pd_shift"])!=24 for p in peers):
        raise ValueError("neighboring PLL field layout differs")
    row["pd_reg"]="0x0340"
    descriptor=" { "+", ".join(f".{k} = {v}" for k,v in row.items())+", .rst_bar_mask = BIT(23), .fmin = 1500000000UL, .fmax = 3800000000UL },\n"
    text=candidate.decode()
    anchor="static const struct mtk_pll_data a31_plls[] = {\n"
    if text.count(anchor)!=1 or ".id = CLK_APMIXED_MSDCPLL" in text:
        raise ValueError("unexpected candidate")
    result=text.replace(anchor,anchor+descriptor,1)
    return result,{"id":row["id"],"old_pd_reg":"0x0320","candidate_pd_reg":row["pd_reg"],
        "pcw_reg":row["pcw_reg"],"corroborating_register_macros":["MSDCPLL_CON1","MMPLL_CON1"],
        "peer_plls_with_shared_pcw_pd_register":len(peers),"candidate_count":236,
        "hardware_verified":False,"provider_registered":False,"flashable":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("donor","stock","candidate","output","report"):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    result,report=generate(a.donor.read_bytes(),a.stock.read_bytes(),a.candidate.read_bytes())
    a.output.write_text(result)
    a.report.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    main()

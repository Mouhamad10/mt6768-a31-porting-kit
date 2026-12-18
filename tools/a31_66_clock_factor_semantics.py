#!/usr/bin/env python3
"""Restore A31 stock fixed-factor rate propagation using implementation evidence.

The older compile probe compared FACTOR macros only. The effective flags
are determined by the registration function, not the initializer alone.
Do not change gates, PLLs, muxes or register a provider in this step.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

STOCK_BLOB = "c96736dbe6ba03ea19a55efc09233fd8908150bb"
CANDIDATE_PIN = "9e68b99844467feea93878bdf50de60d097ea8ffe7ab93c9ea2b9188126bb640"


def registration_flags(source):
    s = re.sub(r'/\*.*?\*/|//[^\n]*', '', source, flags=re.S)
    match, = re.finditer(r'\b(?:int|void)\s+mtk_clk_register_factors\s*\([^{}]*\)\s*\{', s)
    depth = 1
    end = match.end()
    while depth and end < len(s):
        depth += (s[end] == '{') - (s[end] == '}')
        end += 1
    if depth:
        raise ValueError("unterminated native function")
    body = s[match.end():end]
    call, = re.findall(r'\b(clk_hw_register_fixed_factor|clk_register_fixed_factor)\s*\(([^()]*)\)', body)
    api, args = call
    args = [re.sub(r'\s+', '', a) for a in args.split(',')]
    if len(args) != 6 or args[1:3] != ["ff->name", "ff->parent_name"] or args[4:] != ["ff->mult","ff->div"]:
        raise ValueError("unreviewed registration contract: " + repr(args))
    return {"api": api, "effective_flags_expression": args[3]}


def restore(candidate, stock, native, donor):
    if hashlib.sha1(b"blob "+str(len(stock)).encode()+b"\0"+stock).hexdigest() != STOCK_BLOB:
        raise ValueError("stock implementation is not the pinned A315F blob")
    if hashlib.sha256(candidate).hexdigest() != CANDIDATE_PIN:
        raise ValueError("unexpected 237-descriptor source")
    before = registration_flags(stock.decode())
    after = registration_flags(native.decode())
    reference = registration_flags(donor.decode()) if donor is not None else None
    if before["effective_flags_expression"] != "CLK_SET_RATE_PARENT":
        raise ValueError("unexpected stock effective rate flags")
    if after["api"] != "clk_hw_register_fixed_factor" or after["effective_flags_expression"] != "ff->flags":
        raise ValueError("native registration does not consume descriptor flags as expected")
    text = candidate.decode()
    rows = list(re.finditer(r'\bFACTOR_FLAGS\(([^()]*)\)', text, re.S))
    if len(rows) != 74 or any(m[1].rsplit(",",1)[-1].strip() != "0" for m in rows):
        raise ValueError("unexpected fixed-factor inventory")
    corrected = re.sub(r'\bFACTOR_FLAGS\(([^()]*)\)',
        lambda m: "FACTOR_FLAGS(" + re.sub(r',\s*0\s*$', ', CLK_SET_RATE_PARENT', m[1]) + ")", text)
    if corrected.count("CLK_SET_RATE_PARENT") - text.count("CLK_SET_RATE_PARENT") != 74:
        raise ValueError("wrong correction count")
    return corrected, {"stock":before,"native":after,"donor":reference,
        "decision":"preserve stock A315F registration semantics, not just donor macro flags",
        "changed_descriptors":74,"hardware_verified":False,"provider_registered":False,"flashable":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("candidate","stock","native","donor","output","report"):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    result,report=restore(a.candidate.read_bytes(),a.stock.read_bytes(),a.native.read_bytes(),
                          a.donor.read_bytes() if a.donor.is_file() else None)
    a.output.write_text(result)
    a.report.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    main()

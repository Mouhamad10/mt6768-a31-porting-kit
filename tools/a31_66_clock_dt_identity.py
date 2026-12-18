#!/usr/bin/env python3
"""Prepare an explicitly A31-labelled *offline* DT and audit clock ancestry.

The original SoC compatible and all non-root properties are preserved.
This is not physical board identification or permission to register drivers.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

DT_PIN = "e3f65dc787464707cf980e2e56663960536c58c7eda742a7664e7922114fc033"
C_PIN = "7cb233e8c2a0cd7e03d8113ef27e133682ef3362a58e941c5cef2a420d95fc08"
HEADER_PIN = "eea69cc2653d2c4acfaff2cd05534c1f3d6d6a148917e8060729c1f56a668145"
PROVIDERS = {
    "/topckgen@10000000": "CLK_TOP_",
    "/infracfg_ao@10001000": "CLK_IFR_",
    "/apmixed@1000c000": "CLK_APMIXED_",
}
CONSUMERS = ("/mmc@11230000", "/mmc@11240000", "/pwrap@1000d000")


def run(*args):
    return subprocess.check_output([str(a) for a in args], text=True).strip()


def get(dtb, node, prop, kind="s"):
    return run("fdtget", "-t", kind, dtb, node, prop).split()


def verify(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("unreviewed input " + str(path))
    return raw


def tables(source, binding, expected_count=235):
    ids = {k:int(v) for k,v in re.findall(r"(?m)^#define\s+(CLK_\w+)\s+(\d+)\s*$", binding)}
    parents = {k:re.findall(r'"([^"]+)"', v) for k,v in
               re.findall(r"static const char \* const (\w+)\[\]\s*=\s*\{([^{}]*)\};",source)}
    graph, byid = {}, {}
    def add(ident, name, ancestors):
        domain, = [prefix for prefix in PROVIDERS.values() if ident.startswith(prefix)]
        key = (domain, ids[ident])
        if key in byid or name in graph:
            raise ValueError("duplicate clock " + ident + " " + name)
        byid[key] = name
        graph[name] = ancestors
    for macro, ident, name, parent in re.findall(
        r'(?m)^\s*(FIXED_CLK|FACTOR_FLAGS|GATE_MTK|MUX_GATE_CLR_SET_UPD_FLAGS|MUX|DIV_GATE)\(\s*(CLK_\w+)\s*,\s*"([^"]+)"\s*,\s*("[^"]+"|\w+)\s*,', source):
        if parent == "NULL":
            ancestry = []
        elif parent.startswith('"'):
            ancestry = [parent.strip('"')]
        else:
            ancestry = parents[parent]
        add(ident,name,ancestry)
    for ident,name in re.findall(r'\.id\s*=\s*(CLK_APMIXED_\w+)\s*,\s*\.name\s*=\s*"([^"]+)"',source):
        add(ident,name,["clk26m"])
    if len(graph) != expected_count:
        raise ValueError("unexpected descriptor count " + str(len(graph)))
    return graph, byid


def unresolved(graph, root):
    missing = set()
    def visit(name, trail):
        if name in trail:
            raise ValueError("clock parent cycle: " + " -> ".join(trail + [name]))
        if name not in graph:
            missing.add(name)
            return
        for parent in graph[name]:
            visit(parent, trail + [name])
    visit(root, [])
    return sorted(missing)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("dtb","clock_source","binding","output","report"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    verify(a.dtb, DT_PIN)
    source = verify(a.clock_source,C_PIN).decode()
    binding = verify(a.binding,HEADER_PIN).decode()
    graph, byid = tables(source,binding)
    if a.output.resolve() == a.dtb.resolve():
        raise ValueError("do not overwrite original DT")
    if get(a.dtb,"/","compatible") != ["mediatek,MT6768"]:
        raise ValueError("unexpected root compatible")
    if run("fdtget",a.dtb,"/","model") != "Samsung Galaxy A31":
        raise ValueError("unexpected candidate model")
    shutil.copyfile(a.dtb,a.output)
    run("fdtput","-t","s",a.output,"/","compatible","samsung,a31","mediatek,MT6768")
    if get(a.output,"/","compatible") != ["samsung,a31","mediatek,MT6768"]:
        raise ValueError("root compatible update failed")
    # Compare canonical decompilations: only the exact root compatible may differ.
    old = run("dtc","-q","-I","dtb","-O","dts","-s",a.dtb)
    new = run("dtc","-q","-I","dtb","-O","dts","-s",a.output)
    anchor = 'compatible = "mediatek,MT6768";'
    if old.count(anchor) != 1:
        raise ValueError("ambiguous root compatible")
    expected = old.replace(anchor, r'compatible = "samsung,a31\0mediatek,MT6768";')
    if new != expected:
        raise ValueError("unexpected non-root DT changes")
    handles = {}
    for path,prefix in PROVIDERS.items():
        if get(a.output,path,"#clock-cells","u") != ["1"]:
            raise ValueError("unexpected provider cells")
        handles[int(get(a.output,path,"phandle","x")[0],16)] = (path,prefix)
    for node in ("clk26m","clk13m","clk32k","ulposc1"):
        path = "/clocks/" + node
        if get(a.output,path,"compatible") != ["fixed-clock"] or get(a.output,path,"#clock-cells","u") != ["0"]:
            raise ValueError("unreviewed fixed-clock source")
        handles[int(get(a.output,path,"phandle","x")[0],16)] = (path,None)
        if node in graph:
            raise ValueError("fixed clock name collision " + node)
        graph[node] = []
    records = {}
    for path in CONSUMERS:
        names = get(a.output,path,"clock-names")
        cells = iter(int(x,16) for x in get(a.output,path,"clocks","x"))
        rows = []
        for handle in cells:
            provider,prefix = handles[handle]
            cid = next(cells) if prefix else None
            name = byid[(prefix,cid)] if prefix else provider.rsplit("/",1)[-1]
            rows.append({"provider":provider,"id":cid,"clock":name,
                         "unresolved_possible_parents":unresolved(graph,name)})
        if len(rows) != len(names):
            raise ValueError("clock-names count mismatch")
        records[path] = dict(zip(names,rows))
    a.report.write_text(json.dumps({"root_identity_is_synthetic":True,
        "candidate_dt_sha256":hashlib.sha256(a.output.read_bytes()).hexdigest(),
        "candidate_descriptors":len(byid),"consumer_clock_paths":records,
        "current_hardware_mux_selection_verified":False,
        "provider_registered":False,"flashable":False},indent=2)+"\n")


if __name__ == "__main__":
    main()

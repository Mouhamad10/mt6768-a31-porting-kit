#!/usr/bin/env python3
"""Prove the corrected candidate closes the previously audited storage graph.

No runtime clock state, rate programming, or device-tree certification.
"""
import argparse
import hashlib
import json
from pathlib import Path

from a31_66_clock_dt_identity import C_PIN, HEADER_PIN, PROVIDERS, tables, unresolved

REVISED_PIN = "ca4f556713130142c80e1265c0e0098c4c1271529ec4936294b30344f53717e1"
AUDIT_PIN = "dbea9853a7ecc2bfbfc4363f00a95fafac63564f579433901de4385207ac3a64"
FIXED_ROOTS = ("clk26m", "clk13m", "clk32k", "ulposc1")


def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("unreviewed " + str(path))
    return data.decode()


def compare(old, revised, binding, audit):
    old_graph, old_ids = tables(old, binding, 235)
    graph, ids = tables(revised, binding, 236)
    if set(ids) - set(old_ids) != {("CLK_APMIXED_", 7)}:
        raise ValueError("unexpected new provider ID")
    if any(ids[k] != v for k, v in old_ids.items()):
        raise ValueError("existing provider ID changed")
    if set(graph) - set(old_graph) != {"msdcpll"} or any(graph[k] != v for k,v in old_graph.items()):
        raise ValueError("existing parent graph changed")
    if graph["msdcpll"] != ["clk26m"]:
        raise ValueError("unexpected MSDCPLL root")
    for name in FIXED_ROOTS:
        if name in old_graph or name in graph:
            raise ValueError("fixed source collision")
        old_graph[name] = graph[name] = []
    if audit["candidate_descriptors"] != 235 or audit["provider_registered"] or audit["flashable"]:
        raise ValueError("unexpected baseline audit")
    records = {}
    resolved = 0
    for path, entries in audit["consumer_clock_paths"].items():
        records[path] = {}
        for key, item in entries.items():
            provider, cid, name = item["provider"], item["id"], item["clock"]
            if cid is not None and ids[(PROVIDERS[provider], cid)] != name:
                raise ValueError("DT clock lookup changed")
            before = unresolved(old_graph, name)
            after = unresolved(graph, name)
            if before != item["unresolved_possible_parents"] or after:
                raise ValueError("unclosed ancestry " + path + "/" + key)
            resolved += bool(before)
            records[path][key] = dict(item, previously_unresolved=before, unresolved_possible_parents=after)
    if sum(map(len,records.values())) != 9 or resolved != 5:
        raise ValueError("unexpected consumer inventory")
    return {"candidate_descriptors":236,"consumer_clocks":9,"newly_closed_paths":resolved,
            "consumer_clock_paths":records,"hardware_verified":False,
            "root_identity_is_synthetic":True,"provider_registered":False,"flashable":False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("old","revised","binding","audit","output"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    report = compare(checked(a.old,C_PIN),checked(a.revised,REVISED_PIN),
                     checked(a.binding,HEADER_PIN),json.loads(checked(a.audit,AUDIT_PIN)))
    a.output.write_text(json.dumps(report,indent=2)+"\n")


if __name__ == "__main__":
    main()

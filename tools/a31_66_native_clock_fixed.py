#!/usr/bin/env python3
"""Port MT6768 fixed/factor clock data to the native ACK clk_hw API.

No OF provider or initcall is registered. Keep the raw donor clock definitions,
use the native allocation/registration contracts and retain their errors.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

DONOR_PIN = "39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb"

DECL = re.compile(
    r"(?m)^[ \t]*static\s+(?:const\s+)?struct\s+"
    r"(mtk_fixed_clk|mtk_fixed_factor)\s+(\w+)\s*\[\s*\]"
    r"\s*(?:__initconst\s*)?=\s*\{"
)


def uncomment(source):
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)


def extract(source):
    clean = uncomment(source)
    found = []
    for match in DECL.finditer(clean):
        start = match.end()
        depth = 1
        for end in range(start, len(clean)):
            if clean[end] == "{":
                depth += 1
            elif clean[end] == "}":
                depth -= 1
                if depth == 0:
                    break
        else:
            raise ValueError("unterminated clock table")
        if not re.match(r"\s*;", clean[end+1:]):
            raise ValueError("unexpected table terminator")
        kind, name = match.groups()
        body = clean[start:end]
        macro = "FIXED_CLK" if kind == "mtk_fixed_clk" else "FACTOR"
        # Only native common-clock initializer forms are allowed. Reject
        # custom donor macros and preprocessor-dependent tables.
        row = re.compile(r'\b' + macro + r'\s*\(([^()]*)\)\s*,?', re.S)
        matches = list(row.finditer(body))
        if not matches or row.sub("", body).strip():
            raise ValueError("unsupported initializer in " + name)
        found.append((kind, name, body, len(matches)))
    if not found or len({x[1] for x in found}) != len(found):
        raise ValueError("missing or duplicate native-compatible clock table")
    return found


def generate(source):
    tables = extract(source)
    if not any(kind == "mtk_fixed_factor" for kind, *_ in tables):
        raise ValueError("no fixed-factor clock table")
    headers = ['#include <linux/clk-provider.h>', '#include <linux/err.h>',
               '#include <linux/kernel.h>', '#include "clk-mtk.h"',
               '#include <dt-bindings/clock/mt6768-clk.h>']
    chunks = ["/* Compile-only MT6768 clock migration; no provider registration. */",
              *headers, ""]
    report = []
    for kind, name, body, count in tables:
        fn = ("mtk_clk_register_fixed_clks" if kind == "mtk_fixed_clk"
              else "mtk_clk_register_factors")
        # Donor FACTOR sets flags=0; native FACTOR adds CLK_SET_RATE_PARENT.
        # Preserve the donor's rate propagation policy explicitly.
        if kind == "mtk_fixed_factor":
            body = re.sub(r'\bFACTOR\s*\(([^()]*)\)',
                          lambda m: "FACTOR_FLAGS(" + m[1] + ", 0)", body)
        chunks += [f"static const struct {kind} {name}[] = {{" + body + "};",
                   f"static int __used a31_register_{name}(struct clk_hw_onecell_data *data)",
                   "{", f"\treturn {fn}({name}, ARRAY_SIZE({name}), data);", "}", ""]
        report.append({"type": kind, "table": name, "entries": count, "native_api": fn})
    return "\n".join(chunks), report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("donor_dir", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("report", type=Path)
    a = p.parse_args()
    paths = sorted(a.donor_dir.glob("*6768*.c"))
    matches = [f for f in paths if '"mediatek,topckgen"' in f.read_text()
               and DECL.search(uncomment(f.read_text()))]
    if len(matches) != 1:
        raise ValueError("ambiguous MT6768 top clock source: " + repr(matches))
    source = matches[0]
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DONOR_PIN:
        raise ValueError("unreviewed MT6768 clock source")
    result, tables = generate(raw.decode())
    a.out.write_text(result)
    a.report.write_text(json.dumps({"donor_file": source.name,
        "donor_sha256": hashlib.sha256(raw).hexdigest(), "tables": tables,
        "provider_registered": False, "flashable": False}, indent=2) + "\n")


if __name__ == "__main__":
    main()

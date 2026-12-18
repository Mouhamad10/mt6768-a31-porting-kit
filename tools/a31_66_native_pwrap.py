#!/usr/bin/env python3
"""Replace the vendor AEE diagnostic dependency, retaining every warning.
The resulting PWRAP source is a compile probe, not approved for hardware.
"""
import argparse
import hashlib
from pathlib import Path
import re

PIN = "0237268b9d355fce8ac61b17ddb4016a9ecb1dabad3dfb75e9489da91d5c0e81"
CALL = re.compile(r'aee_kernel_warning\(("PWRAP:[^"\n]+"),\s*("PWRAP[^"\n]*")\);')


def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unreviewed PWRAP source")
    s = raw.decode()
    if s.count("#include <mt-plat/aee.h>") != 1:
        raise ValueError("unexpected AEE include")
    if len(CALL.findall(s)) != 6:
        raise ValueError("unexpected AEE call inventory")
    s = s.replace("#include <mt-plat/aee.h>", "#include <linux/printk.h>")
    # AEE's crash-report side effect is not available in ACK. Preserve
    # all six diagnostic messages and surrounding recovery/error handling.
    s = CALL.sub(lambda m: 'pr_err("A31 PWRAP: %s: %s\\n", ' +
                 m[1] + ', ' + m[2] + ');', s)
    if re.search(r'^\s*aee_kernel_warning\(', s, re.M):
        raise ValueError("unadapted AEE calls")
    return s


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    a.output.write_text(generate(a.source.read_bytes()))

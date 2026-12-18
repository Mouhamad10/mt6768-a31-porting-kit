#!/usr/bin/env python3
"""Merge exact board-evidenced MSDC TOP ownership into the RTC/storage candidate."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from a31_66_rtc_dedup import parse, check, cell

INPUT = '9f6ad918da30ef3885bd02225f7d0852618c238b64e7bed35d0851040b9dcd6d'
STOCK = '2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8'
PAIRS = [('/mmc@11230000', '/msdc0_top@11cd0000', 0x11230000, 0x11cd0000),
         ('/mmc@11240000', '/msdc1_top@11c90000', 0x11240000, 0x11c90000)]

def sha(b): return hashlib.sha256(b).hexdigest()

def owners(nodes, base):
    result = []
    for path, props in nodes.items():
        if not (path.count('/') == 1 or path.startswith('/soc/') and path.count('/') == 2):
            continue
        if props.get('status', b'okay\0') not in (b'okay\0', b'ok\0'):
            continue
        reg = props.get('reg', b'')
        if not reg: continue
        check(len(reg) % 16 == 0, 'unexpected root register format: ' + path)
        for addr, size in struct.iter_unpack('>QQ', reg):
            if size and addr < base + 0x1000 and addr + size > base:
                result.append((path, addr, size))
    return sorted(result)

def transform(data, stock):
    check(sha(data) == INPUT and sha(stock) == STOCK, 'unreviewed input')
    h, n, ends, names = parse(data)
    _, s, _, _ = parse(stock)
    for path in ('/', '/soc'):
        check(n[path]['#address-cells'] == n[path]['#size-cells'] == cell(2), 'unexpected address geometry')
    check(n['/soc']['ranges'] == b'' and n['/soc'].get('status',b'okay\0') == b'okay\0', 'nonidentity or disabled /soc')
    check(n['/']['compatible'] == b'samsung,a31\0mediatek,MT6768\0', 'wrong board')
    edits = []
    for host, alias, host_base, base in PAIRS:
        p, a = n[host], n[alias]
        check(p['compatible'] == b'mediatek,mt6768-mmc\0' and p['status'] == b'okay\0', 'wrong MMC host')
        check(p['reg'] == struct.pack('>QQQQ', host_base, 0x10000, base, 0x1000), 'wrong MMC windows')
        check(a == s[alias] and set(a) == {'compatible','reg'}, 'legacy TOP alias differs from stock or has references')
        check(a['reg'] == struct.pack('>QQ', base, 0x1000), 'wrong TOP range')
        check(not any(x.startswith(alias + '/') for x in n), 'legacy TOP children')
        check(owners(n, base) == sorted([(host, base, 0x1000), (alias, base, 0x1000)]), 'unexpected resource owner')
        edits.append((ends[alias], alias))
    key = names.index(b'status\0')
    value = b'disabled\0'
    prop = cell(3) + cell(len(value)) + cell(key) + value + b'\0' * ((-len(value)) % 4)
    result = bytearray(data)
    for pos, alias in sorted(edits, reverse=True):
        result[pos:pos] = prop
        n[alias]['status'] = value
    delta = len(prop) * len(edits)
    h[1] += delta; h[3] += delta; h[9] += delta
    struct.pack_into('>10I', result, 0, *h)
    result = bytes(result)
    _, actual, _, _ = parse(result)
    check(actual == n, 'unexpected semantic mutation')
    for host, alias, host_base, base in PAIRS:
        check(owners(actual, base) == [(host, base, 0x1000)], 'TOP ownership not exclusive')
    return result, {'input_sha256': INPUT, 'stock_sha256': STOCK, 'output_sha256': sha(result),
                    'changed_properties': 2, 'delta_bytes': delta,
                    'changes': [{'host': h, 'alias': a, 'base': hex(b), 'size': 4096, 'status': 'disabled'} for h,a,_,b in PAIRS],
                    'scope': 'enabled root and direct identity-mapped /soc resource windows only',
                    'rtc_nvmem_preserved': True, 'gpio18_vmch_preserved': True, 'irq_routing_preserved': True,
                    'probe_blocked': True, 'hardware_verified': False, 'flashable': False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for x in ('input', 'stock', 'output', 'report'): p.add_argument(x, type=Path)
    a = p.parse_args(); data, report = transform(a.input.read_bytes(), a.stock.read_bytes())
    a.output.write_bytes(data); a.report.write_text(json.dumps(report, indent=2)+'\n')
if __name__ == '__main__': main()

#!/usr/bin/env python3
"""Conservative source-contract gate; not proof of runtime ABI compatibility."""
import argparse
import json
from pathlib import Path
import re

FUNCTIONS = (
    'mtk_alloc_clk_data', 'mtk_clk_register_fixed_clks',
    'mtk_clk_register_factors', 'mtk_clk_register_composites',
    'mtk_clk_register_gates', 'mtk_clk_register_muxes', 'mtk_clk_register_plls',
)
STRUCTS = ('mtk_gate', 'mtk_mux', 'mtk_pll_data', 'mtk_fixed_factor', 'mtk_composite')
HEADERS = ('clk-mtk.h', 'clk-gate.h', 'clk-mux.h', 'clk-pll.h')
EXPECTED_QUARANTINED = (
    'mtk_alloc_clk_data', 'mtk_clk_register_fixed_clks',
    'mtk_clk_register_factors', 'mtk_clk_register_composites',
    'mtk_clk_register_gates', 'mtk_clk_register_muxes',
    'mtk_clk_register_plls', 'mtk_gate', 'mtk_mux', 'mtk_pll_data',
    'mtk_fixed_factor',
)


def contract(root):
    source = '\n'.join((root / name).read_text() for name in HEADERS if (root / name).is_file())
    source = re.sub(r'/\*.*?\*/|//[^\n]*', '', source, flags=re.S)
    result = {}
    for name in FUNCTIONS:
        result[name] = re.findall(r'(?m)^[^\n;{}]*\b' + name + r'\s*\([^;{}]+\);', source)
    for name in STRUCTS:
        result[name] = re.findall(r'(?m)^struct ' + name + r'\s*\{[^{}]*\};', source)
    # Retain types, identifiers, field order and punctuation; ignore whitespace.
    return {name: [' '.join(re.findall(r'\w+|[^\s\w]', value)) for value in values]
            for name, values in result.items()}


def compare(donor, kernel):
    left, right = contract(donor), contract(kernel)
    entries = {name: {'donor': left[name], 'kernel': right[name],
                      'match': len(left[name]) == len(right[name]) == 1 and left[name] == right[name]}
               for name in left}
    blocked = [name for name, entry in entries.items() if not entry['match']]
    return {'status': 'blocked' if blocked else 'source_contract_match',
            'runtime_abi_verified': False, 'blocked': blocked, 'entries': entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--donor', type=Path, required=True)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--report-only', action='store_true', help='diagnostic only; not an acceptance gate')
    parser.add_argument(
        '--expect-quarantined', action='store_true',
        help='pass only for the exact reviewed incompatible donor/ACK contract',
    )
    args = parser.parse_args()
    report = compare(args.donor, args.kernel)
    report['quarantine_expected'] = list(EXPECTED_QUARANTINED)
    report['quarantine_match'] = report['blocked'] == list(EXPECTED_QUARANTINED)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + '\n')
    print(report['status'], ', '.join(report['blocked']))
    if args.expect_quarantined:
        return 0 if report['status'] == 'blocked' and report['quarantine_match'] else 3
    return 2 if report['blocked'] and not args.report_only else 0


if __name__ == '__main__':
    raise SystemExit(main())

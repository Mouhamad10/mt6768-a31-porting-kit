#!/usr/bin/env python3
"""Port only the stock-backed MT6358 VMC selector geometry to native ACK.
Compile candidate for A31; not a release or hardware-validated regulator.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

PINS = (
    '09b7e6bfafa482857a748284c184d7a66615fe84a91c1913504bbe49dcd7fb1d',
    '8a399fcfbf2f534655a5315aafcdfa86f26e42aa25b3bbe7b16372664b8ebef1',
    '2b1b069a9a7e9dc4d0c7f7c00363cd4b76b074c4df415c54e67d53f55499eb4a',
    'abf83ecc139e1612cf1999e8395369700549d216ce511f85e308c842ec9f42e6',
    '0c6f3b0b09b0e7d8c8960d94ee0a0548305ed343d0cc500b2e24b145702dfa51',
)


def array(s, name):
    body, = re.findall(r'\b' + name + r'\[\]\s*=\s*\{([^{}]*)\};', s)
    return [int(v.strip(), 0) for v in body.split(',') if v.strip()]


def ranges(s, name):
    body, = re.findall(r'\b' + name + r'\[\]\s*=\s*\{([^{}]*)\};', s)
    rows = re.findall(r'REGULATOR_LINEAR_RANGE\(([^()]*)\)', body)
    return [tuple(int(v.strip(), 0) for v in row.split(',')) for row in rows]


def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError('unexpected source anchor: ' + old[:70])
    return s.replace(old, new, 1)


def generate(*raw):
    if tuple(hashlib.sha256(x).hexdigest() for x in raw) != PINS:
        raise ValueError('unreviewed source')
    n, d, nh, dh, mfd = (x.decode() for x in raw)
    register_values = {}
    for rail in ('VEMC', 'VMCH', 'VMC'):
        for name in (f'MT6358_LDO_{rail}_CON0', f'MT6358_LDO_{rail}_CON1', f'MT6358_{rail}_ANA_CON0'):
            values = [int(re.search(r'^#define\s+' + name + r'\s+(0x[0-9a-fA-F]+)\s*$', s, re.M)[1], 16) for s in (nh, dh)]
            if values[0] != values[1]:
                raise ValueError('register mismatch: ' + name)
            register_values[name] = values[0]
    coarse = dict(zip(array(n, 'vmch_vemc_idx'), array(n, 'vmch_vemc_voltages')))
    if coarse != {i: v for i, v in enumerate(array(d, 'vmch_vemc_voltages')) if v}:
        raise ValueError('VEMC/VMCH selector mismatch')
    rows = ranges(d, 'buck_volt_range5')
    if len(rows) != 7:
        raise ValueError('unexpected calibration range count')
    selectors = {}
    for voltage, first, last, step in rows:
        if not 0 <= first <= last <= 0xd00 or step < 0:
            raise ValueError('invalid VMC range')
        for selector in range(first, last + 1):
            if selector in selectors:
                raise ValueError('overlapping VMC selectors')
            selectors[selector] = voltage + (selector - first) * step
    if (min(selectors.values()), max(selectors.values())) != (1800000, 3300000):
        raise ValueError('VMC voltage limit changed')
    if any(selectors.get(i << 8) != v for i, v in zip(array(n, 'vmc_idx'), array(n, 'vmc_voltages'))):
        raise ValueError('native coarse selectors not preserved')
    if '"mt6358-regulator"' not in mfd or '"mediatek,mt6358-regulator"' not in mfd:
        raise ValueError('native MFD child binding missing')
    ops, = re.findall(r'static const struct regulator_ops mt6358_vmc_ops = \{[^{}]*\};', d)
    # Preserve donor range and read/write behavior, native structures and all
    # other rails. MT6366 remains unchanged. No voltage policy is overridden.
    extra = '#include <linux/linear_range.h>\n'
    n = once(n, '#include <linux/mfd/mt6358/registers.h>', extra + '#include <linux/mfd/mt6358/registers.h>')
    extra = 'static const struct linear_range a31_vmc_ranges[] = {\n'
    extra += ''.join(f'\tREGULATOR_LINEAR_RANGE({v}, {lo:#x}, {hi:#x}, {step}),\n' for v, lo, hi, step in rows)
    extra += '};\n\n' + ops + '\n\n'
    n = once(n, 'static const struct mt6358_regulator_info mt6358_regulators[] = {', extra + 'static const struct mt6358_regulator_info mt6358_regulators[] = {')
    old = '\tMT6358_LDO("ldo_vmc", VMC, vmc_voltages, vmc_idx,\n\t\t   MT6358_LDO_VMC_CON0, 0, MT6358_VMC_ANA_CON0, 0xf00),'
    new = '''\t[MT6358_ID_VMC] = {
		.desc = {
			.name = "VMC",
			.of_match = of_match_ptr("ldo_vmc"),
			.ops = &mt6358_vmc_ops,
			.type = REGULATOR_VOLTAGE,
			.id = MT6358_ID_VMC,
			.owner = THIS_MODULE,
			.n_voltages = 0xd01,
			.linear_ranges = a31_vmc_ranges,
			.n_linear_ranges = ARRAY_SIZE(a31_vmc_ranges),
			.vsel_reg = MT6358_VMC_ANA_CON0,
			.vsel_mask = 0xfff,
			.enable_reg = MT6358_LDO_VMC_CON0,
			.enable_mask = BIT(0),
		},
		.status_reg = MT6358_LDO_VMC_CON1,
		.qi = BIT(15),
	},'''
    n = once(n, old, new)
    return n, {'registers': register_values, 'vemc_vmch_selectors': coarse,
               'vmc_ranges': rows, 'vmc_selector_count': len(selectors),
               'vmc_voltage_min_uv': min(selectors.values()),
               'vmc_voltage_max_uv': max(selectors.values()),
               'physical_verified': False, 'flashable': False}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('contracts', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('report', type=Path)
    a = p.parse_args()
    source, report = generate(*( (a.contracts / name).read_bytes() for name in (
        'native.c', 'donor.c', 'native-registers.h', 'donor-registers.h', 'native-mfd-core.c')))
    a.output.write_text(source)
    a.report.write_text(json.dumps(report, indent=2) + '\n')

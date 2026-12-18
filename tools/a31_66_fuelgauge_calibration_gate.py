#!/usr/bin/env python3
"""Require the bound fuel-gauge node and complete stock calibration before I/O.

Apply only after the reviewed DT lifetime patch. No battery thresholds,
calibration values, register operations or charging policies are changed.
"""
import argparse
import re
from pathlib import Path


def transform(source):
    a = source.index("static int s2mu106_fuelgauge_parse_dt(")
    b = source.index("\n\treturn 0;\n}", a)
    body = source[a:b]

    def once(text, old, new):
        if text.count(old) != 1:
            raise ValueError("unexpected source anchor: " + repr(old))
        return text.replace(old, new, 1)

    body = once(body,
        'struct device_node *np = of_find_node_by_name(NULL, "s2mu106-fuelgauge");',
        'struct device_node *np = of_node_get(fuelgauge->i2c->dev.of_node);')
    body = once(body,
        '\t\tif (!np) {\n\t\t\tpr_err("%s battery_params node NULL\\n", __func__);\n#if defined(CONFIG_BATTERY_AGE_FORECAST)\n\t\t\treturn -EINVAL;\n#endif\n\t\t} else {',
        '\t\tif (!np) {\n\t\t\tpr_err("%s battery_params node NULL\\n", __func__);\n\t\t\treturn -ENODEV;\n\t\t} else {')
    # Preserve the exact original reads, but stop on malformed or missing
    # calibration rather than programming the device using zeroed tables.
    fields = {
        "battery,battery_table3": 88,
        "battery,battery_table4": 22,
        "battery,batcap": 4,
        "battery,soc_arr_val": 22,
        "battery,ocv_arr_val": 22,
    }
    for prop, size in fields.items():
        pattern = (r'(?P<read>\t\t\tret = of_property_read_u32_array\(np, "'
                   + re.escape(prop) + r'",[\s\S]*?, ' + str(size)
                   + r'\);\n)\t\t\tif \(ret < 0\)\n'
                   + r'\t\t\t\tpr_err\("[^"\n]*", __func__\);\n')
        m = list(re.finditer(pattern, body))
        if len(m) != 1:
            raise ValueError("unexpected calibration read: " + prop)
        original = m[0].group("read")
        gate = ('\t\t\tif (of_property_count_u32_elems(np, "' + prop + '") != '
                + str(size) + ') {\n\t\t\t\tof_node_put(np);\n'
                + '\t\t\t\treturn -EINVAL;\n\t\t\t}\n')
        replacement = (gate + original + '\t\t\tif (ret < 0) {\n'
                       '\t\t\t\tof_node_put(np);\n\t\t\t\treturn ret;\n\t\t\t}\n')
        body = body[:m[0].start()] + replacement + body[m[0].end():]
    # Reject invalid/missing capacity inputs rather than guessing defaults.
    for prop in ("capacity_max", "capacity_min", "capacity_full"):
        marker = ('\t\tret = of_property_read_u32(np, "fuelgauge,' + prop + '",')
        i = body.index(marker)
        j = body.index('\n', body.index('__func__', i)) + 1
        old = body[i:j]
        if 'if (ret < 0)' not in old or 'pr_err(' not in old:
            raise ValueError("unexpected capacity property: " + prop)
        read = old.split('\n\t\tif (ret < 0)',1)[0]
        body = once(body, old, read + '\n\t\tif (ret < 0) {\n'
                    '\t\t\tof_node_put(np);\n\t\t\treturn ret;\n\t\t}\n')
    source = source[:a] + body + source[b:]
    old = '\ti2c_set_clientdata(client, fuelgauge);\n\tfuelgauge->capacity_max'
    new = '''	if (!fuelgauge->pdata->capacity_full ||
	    fuelgauge->pdata->capacity_max <= fuelgauge->pdata->capacity_min) {
		ret = -EINVAL;
		goto err_parse_dt;
	}

	fuelgauge->dev = &client->dev;
	i2c_set_clientdata(client, fuelgauge);
	fuelgauge->capacity_max'''
    source = once(source, old, new)
    return source


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    a = p.parse_args()
    a.source.write_text(transform(a.source.read_text()))

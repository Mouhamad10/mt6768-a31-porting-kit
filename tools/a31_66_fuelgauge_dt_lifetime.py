#!/usr/bin/env python3
"""Repair DT references, probe deferral and allocation ownership in staged FG."""
import argparse
from pathlib import Path


def transform(src, header):
    def once(s, old, new):
        if s.count(old) != 1:
            raise ValueError("unexpected source layout: " + repr(old))
        return s.replace(old, new, 1)

    a = src.index("static int s2mu106_fuelgauge_parse_dt(")
    b = src.index("\n\treturn 0;\n}", a)
    body = src[a:b]
    if body.count("of_find_node_by_name(") != 4 or body.count("of_node_put(np);") != 3:
        raise ValueError("unexpected DT node references")
    body = once(body, 'if (np == NULL) {\n\t\tpr_err("%s np NULL\\n", __func__);\n\t} else {',
                'if (np == NULL) {\n\t\tpr_err("%s np NULL\\n", __func__);\n\t\treturn -ENODEV;\n\t} else {')
    body = once(body, '\t\tif (fuelgauge->pdata->fg_irq < 0)\n',
                '\t\tif (fuelgauge->pdata->fg_irq == -EPROBE_DEFER) {\n\t\t\tof_node_put(np);\n\t\t\treturn -EPROBE_DEFER;\n\t\t}\n\t\tif (fuelgauge->pdata->fg_irq < 0)\n')
    for name in ("cable-info", "battery", "battery_params"):
        line = '\t\tnp = of_find_node_by_name(NULL, "' + name + '");'
        body = once(body, line, '\t\tof_node_put(np);\n' + line)
    body = once(body, '\t\t\tfuelgauge->cv_data = kzalloc(len, GFP_KERNEL);',
                '''			if (len <= 0 || len % sizeof(struct cv_slope)) {
				of_node_put(np);
				return -EINVAL;
			}
			fuelgauge->cv_data = devm_kzalloc(&fuelgauge->i2c->dev,
							len, GFP_KERNEL);
			if (!fuelgauge->cv_data) {
				of_node_put(np);
				return -ENOMEM;
			}''')
    body = once(body, '\t\t\t\tkfree(fuelgauge->cv_data);',
                '\t\t\t\tdevm_kfree(&fuelgauge->i2c->dev, fuelgauge->cv_data);\n\t\t\t\tfuelgauge->cv_data_length = 0;')
    # The base importer now owns the exact five-profile age parser.
    # Keep its failure releases, but let the shared exit release the success
    # reference once, instead of releasing the same node twice.
    if "devm_kcalloc(&fuelgauge->i2c->dev," not in body or "BUG();" in body:
        raise ValueError("missing hardened age parser")
    body = once(body,
                '\t\t\tof_node_put(np);\n\t\t\tif (ret)\n\t\t\t\treturn ret;\n\t\t\tfuelgauge->fg_num_age_step = 5;',
                '\t\t\tif (ret) {\n\t\t\t\tof_node_put(np);\n\t\t\t\treturn ret;\n\t\t\t}\n\t\t\tfuelgauge->fg_num_age_step = 5;')
    body += '\n\tof_node_put(np);\n'
    src = src[:a] + body + src[b:]
    if src.count("\n\tif (!fuelgauge->pdata) {") != 1:
        raise ValueError("missing base probe pdata validation")
    src = once(src, '\t\t\t\tret = enable_irq_wake(fuelgauge->fg_irq);\n',
               '\t\t\t\tret = enable_irq_wake(fuelgauge->fg_irq);\n\t\t\t\tfuelgauge->irq_wake_enabled = (ret == 0);\n')
    src = once(src, '\t\t\t\tdisable_irq_wake(fuelgauge->fg_irq);\n',
               '\t\t\t\tif (fuelgauge->irq_wake_enabled)\n\t\t\t\t\tdisable_irq_wake(fuelgauge->fg_irq);\n')
    header = once(header, '\tint fg_irq;\n\tbool probe_done;', '\tint fg_irq;\n\tbool irq_wake_enabled;\n\tbool probe_done;')
    return src, header


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("header", type=Path)
    a = p.parse_args()
    source, header = transform(a.source.read_text(), a.header.read_text())
    a.source.write_text(source)
    a.header.write_text(header)

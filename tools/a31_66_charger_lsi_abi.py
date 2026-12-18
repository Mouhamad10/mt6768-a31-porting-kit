#!/usr/bin/env python3
"""Import the exact stock modular LSI property enum for a compile-only probe."""
import hashlib
import re
import sys
from pathlib import Path

stock, compat = map(Path, sys.argv[1:])
raw = stock.read_bytes()
assert hashlib.sha256(raw).hexdigest() == "216ee3e8c17a5214b9a16ae19f91d77320c91082f556b04619db543ed4f3035e"
m, = re.finditer(r"enum power_supply_lsi_property\s*\{([^{}]+)\};", raw.decode())
body = m[1]
assert body.count("POWER_SUPPLY_LSI_PROP_MIN = 10000,") == 1
names = re.findall(r"^\s*(POWER_SUPPLY_LSI_PROP_[A-Z0-9_]+)\s*,\s*$", body, re.M)
assert len(names) == len(set(names)) == 36
values = {"POWER_SUPPLY_LSI_PROP_MIN": 10000}
values.update({name: 10001+i for i,name in enumerate(names)})
assert values["POWER_SUPPLY_LSI_PROP_MAX"] == 10036
s = compat.read_text()
for name, value in re.findall(r"^#define (POWER_SUPPLY_LSI_PROP_\w+) (\d+)$", s, re.M):
    assert values[name] == int(value), (name, value, values[name])
s = re.sub(r"^#define POWER_SUPPLY_LSI_PROP_\w+ \d+\n", "", s, flags=re.M)
s += "\n/* Exact stock modular LSI enum; compile-only, not a native sysfs ABI. */\n"
s += "enum power_supply_lsi_property {\n"
s += "".join("\t%s = %d,\n" % pair for pair in values.items())
s += "};\n"
compat.write_text(s)
print("PASS: exact modular LSI property values, existing fuel-gauge IDs preserved")

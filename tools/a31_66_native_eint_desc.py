#!/usr/bin/env python3
"""Generate a non-registering MT6768 EINT descriptor from board evidence.

The donor DT declares 160 lines, and the stock GPIO pin map fits in that
range. This does not establish the complete physical interrupt geometry.
Never infer a seventh bank from the legacy ap_num alone.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from a31_66_dtb_boot_deps import Fdt

DT_PIN = "e3f65dc787464707cf980e2e56663960536c58c7eda742a7664e7922114fc033"
STOCK_EINT_PIN = "b62550ab09cd834b5c59f0f1e27ec39ff17142ed2d11c3a2ab7dd723afee87b9"
BASE_C_PIN = "8a0243299c2dd7d8c4e12dc40595d50d9652f9e6e5c7db11035d18cac9f40e46"


def pin_map(source):
    bodies = re.findall(r'\bmtk_pins_mt6768\[\]\s*=\s*\{(.*?)\n[ \t]*\};', source, re.S)
    if len(bodies) != 1:
        raise ValueError("missing or ambiguous MT6768 pin descriptor")
    body = bodies[0]
    rows = re.findall(r'MTK_PIN\(\s*(\d+),\s*"([^"]+)",\s*MTK_EINT_FUNCTION\(([^,]+),\s*([^)]+)\)', body)
    if not rows or len(rows) != len(re.findall(r'\bMTK_PIN\(', body)):
        raise ValueError("incomplete pin inventory")
    mapping = {}
    for p, name, mode, line in rows:
        p = int(p)
        if p in mapping or name != f"GPIO{p}":
            raise ValueError("invalid GPIO index")
        if mode.strip() == line.strip() == "NO_EINT_SUPPORT":
            mapping[p] = None
        elif mode.strip().isdigit() and line.strip().isdigit():
            mapping[p] = (int(mode), int(line))
        else:
            raise ValueError("unknown EINT mapping")
    if sorted(mapping) != list(range(len(mapping))):
        raise ValueError("non-contiguous GPIO inventory")
    return mapping


def validate_maps(stock, donor, lines):
    if lines != 160 or stock != donor or len(stock) != 187:
        raise ValueError("unreviewed EINT GPIO mapping or domain")
    irq = [v[1] for v in stock.values() if v is not None]
    if len(irq) != len(set(irq)) or min(irq) < 0 or max(irq) != 151:
        raise ValueError("invalid EINT mapping inventory")
    if max(irq) >= lines:
        raise ValueError("EINT mapping outside declared domain")
    return len(irq)


def debounce_table(source):
    body, = re.findall(r'static const unsigned int debounce_time\[\]\s*=\s*\{([^{}]*)\}', source)
    values = [int(v.strip()) for v in body.split(",") if v.strip()]
    if values != [156,313,625,1250,20000,40000,80000,160000,320000,640000]:
        raise ValueError("unreviewed debounce values")
    return values


def generate(stock_header, donor_header, stock_eint, base_c, dtb):
    if hashlib.sha256(dtb.read_bytes()).hexdigest() != DT_PIN:
        raise ValueError("unreviewed DT candidate")
    if hashlib.sha256(stock_eint).hexdigest() != STOCK_EINT_PIN:
        raise ValueError("unreviewed stock EINT")
    if hashlib.sha256(base_c).hexdigest() != BASE_C_PIN:
        raise ValueError("unreviewed pinctrl fixture")
    fdt = Fdt(dtb)
    lines, = fdt.cells("/apirq@1000b000", "mediatek,total-pin-number")
    stock = pin_map(stock_header.decode())
    donor = pin_map(donor_header.decode())
    mapped = validate_maps(stock, donor, lines)
    times = debounce_table(stock_eint.decode())
    for node in ("/pwrap@1000d000/mt6358-pmic", "/i2c@11016000/mt6370@34"):
        line, flags = fdt.cells(node, "interrupts")
        if line not in {v[1] for v in stock.values() if v} or flags not in (1,2,3,4,8):
            raise ValueError("unmapped EINT consumer: " + node)
    # Candidate domain covers only the donor's declared lines, not all
    # possible stock non-GPIO interrupts. Five banks cover 160 lines.
    # No probe/init entry point is emitted; SW debounce is still unported.
    n = base_c.decode()
    anchor = "static const struct mtk_pin_soc mt6768_data = {"
    if n.count(anchor) != 1 or ".eint_hw =" in n:
        raise ValueError("unexpected pinctrl fixture")
    desc = "#include \"mtk-eint.h\"\n\n"
    desc += "static const unsigned int a31_eint_db_time[] = { " + ", ".join(map(str, times)) + ", 0 };\n"
    desc += "static const struct mtk_eint_hw a31_eint_candidate = {\n"
    desc += "\t.port_mask = 7,\n\t.ports = 5,\n\t.ap_num = 160,\n\t.db_cnt = 13,\n\t.db_time = a31_eint_db_time,\n};\n\n"
    n = n.replace(anchor, desc + anchor + "\n\t.eint_hw = &a31_eint_candidate,", 1)
    if re.search(r'\b(?:arch_initcall|module_init|platform_driver_register|mtk_eint_do_init)\s*\(', n):
        raise ValueError("unexpected activation")
    return n, {"gpio_descriptors": len(stock), "mapped_gpio_eints": mapped,
               "max_gpio_eint": 151, "donor_domain_lines": lines,
               "candidate_ports": 5, "stock_declared_lines": 212,
               "stock_declared_ports": 6, "stock_debounce_hw_lines": 13,
               "stock_debounce_us": times,
               "physical_geometry_verified": False, "flashable": False,
               "remaining": ["non-GPIO EINT inventory", "stock software debounce",
                             "hardware debounce reset delay", "runtime IRQ delivery"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("stock_header", "donor_header", "stock_eint", "base_c", "dtb", "out", "report"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    source, report = generate(*(getattr(a, x).read_bytes() for x in
                              ("stock_header", "donor_header", "stock_eint", "base_c")), a.dtb)
    a.out.write_text(source)
    a.report.write_text(json.dumps(report, indent=2) + "\n")

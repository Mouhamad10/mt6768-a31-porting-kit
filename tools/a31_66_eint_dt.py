#!/usr/bin/env python3
"""Produce an offline EINT resource candidate, never a flashable DTB.

The stock A315F boot image contains a separate APIRQ register resource
referenced from pinctrl. Native ACK Paris expects a named EINT resource
and parent IRQ on the pinctrl node itself. Preserve the physical resource
and IRQ while changing only their ownership in the candidate.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from a31_66_dtb_boot_deps import Fdt

PCTL = "/pinctrl"
EINT = "/apirq@1000b000"
BASE_SHA256 = "9acd704015fd8413975798b6c5a1983d82de41f9cd10d53c068a1812083fd201"
STOCK_BOOT_SHA256 = "af9ef4265e3d15bb0cc3ff8c0b968eeb6da0253db305e37908aa649cfba176f1"
STOCK_DTB_SHA256 = "2a8663e228412eed4784156da1afb3edbc8408ec190642b459e54b48efd231a7"
STOCK_REG = [0, 0x1000b000, 0, 0x1000]
STOCK_IRQ = [0, 186, 4]
NAMES = ["gpio", "iocfg_lt", "iocfg_lm", "iocfg_lb", "iocfg_bl",
         "iocfg_rm", "iocfg_rb", "iocfg_rt", "iocfg_tl"]


def plan(fdt):
    def require(ok, reason):
        if not ok:
            raise ValueError(reason)
    require(fdt.strings(PCTL, "compatible") == ["mediatek,mt6768-pinctrl"],
            "unexpected pinctrl binding")
    require(fdt.strings(EINT, "compatible") == ["mediatek,mt6983-eint"],
            "unexpected donor EINT binding")
    require(fdt.cells(EINT, "reg") == STOCK_REG, "EINT resource differs from stock")
    require(fdt.cells(EINT, "interrupts") == STOCK_IRQ + [0], "EINT IRQ differs from stock")
    require(fdt.cells("/", "#address-cells") == [2] and
            fdt.cells("/", "#size-cells") == [2], "unexpected bus cell geometry")
    root_irq = fdt.cells("/", "interrupt-parent")
    require(len(root_irq) == 1, "invalid parent IRQ phandle")
    gic = [p for p in fdt.nodes if "phandle" in fdt.nodes[p]
           and fdt.cells(p, "phandle") == root_irq]
    require(len(gic) == 1 and fdt.strings(gic[0], "compatible") == ["arm,gic-v3"]
            and fdt.cells(gic[0], "#interrupt-cells") == [4], "unexpected GIC binding")
    require(fdt.cells(PCTL, "mediatek,eint") == fdt.cells(EINT, "phandle"),
            "unexpected EINT ownership")
    require(fdt.strings(PCTL, "reg-names") == NAMES, "unexpected pinctrl resource names")
    reg = fdt.cells(PCTL, "reg")
    require(len(reg) == len(NAMES) * 4, "unexpected pinctrl resource count")
    for i in range(0, len(reg), 4):
        addr = (reg[i] << 32) | reg[i + 1]
        size = (reg[i + 2] << 32) | reg[i + 3]
        require(size > 0 and (addr + size <= STOCK_REG[1] or
                addr >= STOCK_REG[1] + STOCK_REG[3]), "EINT resource overlap")
    require("interrupts" not in fdt.nodes[PCTL], "pinctrl already owns parent IRQ")
    require("interrupt-parent" not in fdt.nodes[PCTL], "unexpected explicit IRQ parent")
    require(fdt.cells(PCTL, "#interrupt-cells") == [4], "unexpected consumer IRQ ABI")
    require(fdt.cells(EINT, "mediatek,total-pin-number") == [160],
            "unexpected donor EINT pin count")
    return [
        (PCTL, "reg", "x", reg + STOCK_REG),
        (PCTL, "reg-names", "s", NAMES + ["eint"]),
        (PCTL, "interrupt-parent", "x", root_irq),
        (PCTL, "interrupts", "x", STOCK_IRQ + [0]),
        (PCTL, "mediatek,eint", None, None),
        (EINT, "status", "s", ["disabled"]),
    ]


def apply(base, out, report):
    if hashlib.sha256(base.read_bytes()).hexdigest() != BASE_SHA256:
        raise ValueError("unreviewed composed DTB")
    if base.resolve() == out.resolve():
        raise ValueError("refuse to overwrite source DTB")
    before = Fdt(base)
    changes = plan(before)
    shutil.copyfile(base, out)
    try:
        for path, prop, fmt, values in changes:
            if fmt is None:
                args = ["fdtput", "-d", str(out), path, prop]
            else:
                args = ["fdtput", "-t", fmt, str(out), path, prop] + [
                    format(v, "x") if fmt == "x" else v for v in values]
            subprocess.run(args, check=True)
        after = Fdt(out)
        if before.nodes.keys() != after.nodes.keys():
            raise ValueError("unexpected node change")
        expected = {(p, k) for p, k, _, _ in changes}
        actual = {(p, k) for p in before.nodes
                  for k in before.nodes[p].keys() | after.nodes[p].keys()
                  if before.nodes[p].get(k) != after.nodes[p].get(k)}
        if actual != expected:
            raise ValueError("unexpected property changes")
        for path, prop, fmt, values in changes:
            result = (after.cells(path, prop) if fmt == "x" else
                      after.strings(path, prop) if fmt == "s" else
                      after.nodes[path].get(prop))
            if result != values:
                raise ValueError("DT mutation did not round trip: " + prop)
        report.write_text(json.dumps({
            "stock_boot_sha256": STOCK_BOOT_SHA256,
            "stock_dtb_sha256": STOCK_DTB_SHA256,
            "stock_resource": STOCK_REG,
            "stock_parent_irq": STOCK_IRQ,
            "base_sha256": BASE_SHA256,
            "candidate_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
            "changed_properties": sorted([list(x) for x in actual]),
            "preserved_consumer_irq_cells": 4,
            "native_eint_geometry_verified": False,
            "physical_probe_verified": False,
            "flashable": False,
            "remaining": ["stock 212 vs donor 160 EINT line geometry",
                          "native IRQ domain and debounce behavior",
                          "pinctrl registration and real interrupt delivery"],
        }, indent=2) + "\n")
    except BaseException:
        out.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("report", type=Path)
    a = p.parse_args()
    apply(a.base, a.output, a.report)

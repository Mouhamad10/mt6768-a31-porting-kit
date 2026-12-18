import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from a31_66_eint_irq import EXPECTED, PCTL, plan, validate_domain

class FdtMock:
    def __init__(self):
        self.nodes = {"/": {"interrupt-parent": [1]},
                      "/gic": {"phandle": [1], "#interrupt-cells": [4]},
                      PCTL: {"#interrupt-cells": [4], "phandle": [49], "interrupt-parent": [1], "interrupts": [0, 186, 4, 0]}}
        for node, spec in EXPECTED.items():
            self.nodes[node] = {"interrupt-parent": [49], "interrupts": spec[:]}
    def cells(self, node, prop):
        return self.nodes[node][prop]

class TestIrq(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(plan(FdtMock()), EXPECTED)
    def test_gic_self_parent_maintenance_ppi(self):
        f = FdtMock()
        f.nodes["/gic"]["interrupt-parent"] = [1]
        f.nodes["/gic"]["interrupts"] = [1, 9, 4, 0]
        self.assertEqual(plan(f), EXPECTED)

    def test_nested_interrupt_domains(self):
        f = FdtMock()
        pmic = next(n for n in EXPECTED if "mt6358-pmic" in n)
        charger = next(n for n in EXPECTED if "mt6370" in n)
        f.nodes[pmic]["#interrupt-cells"] = [2]
        f.nodes[charger]["#interrupt-cells"] = [1]
        f.nodes[pmic + "/mt6358_rtc"] = {"interrupts": [64, 0]}
        f.nodes[charger + "/charger"] = {"interrupts": [48, 68, 6, 4, 15, 27, 32, 35, 37, 39, 55]}
        self.assertEqual(plan(f), EXPECTED)

    def test_explicit_parent_and_invalid_graph(self):
        f = FdtMock()
        f.nodes["/bridge"] = {"phandle": [77], "interrupt-parent": [49]}
        f.nodes["/new"] = {"interrupt-parent": [77], "interrupts": [1, 4, 1, 0]}
        with self.assertRaisesRegex(ValueError, "unexpected EINT consumer graph"):
            plan(f)
        f.nodes["/bridge"]["interrupt-parent"] = [77]
        with self.assertRaisesRegex(ValueError, "cycle"):
            plan(f)
        f.nodes["/bridge"]["interrupt-parent"] = [999]
        with self.assertRaisesRegex(ValueError, "invalid interrupt-parent"):
            plan(f)
        f.nodes["/bridge"]["phandle"] = [49]
        with self.assertRaisesRegex(ValueError, "duplicate phandle"):
            plan(f)

    def test_reject_unreviewed(self):
        for mutate in (
            lambda f: f.nodes[PCTL].update({"#interrupt-cells": [2]}),
            lambda f: f.nodes[next(iter(EXPECTED))].update({"interrupts": [144,4,144,1]}),
            lambda f: f.nodes.update({"/new": {"interrupt-parent": [49], "interrupts": [1,4,1,0]}}),
            lambda f: f.nodes.update({"/new": {"interrupts-extended": [49,1,4,1,0]}}),
            lambda f: f.nodes.pop(next(iter(EXPECTED))),
        ):
            f = FdtMock()
            mutate(f)
            with self.assertRaises(ValueError):
                plan(f)
    def test_xlate(self):
        eint = "eint->domain = irq_domain_add_linear(eint->dev->of_node, eint->hw->ap_num, &irq_domain_simple_ops, NULL);"
        domain = """int irq_domain_xlate_onetwocell(int a) {
            *out_hwirq = intspec[0];
            *out_type = intspec[1] & IRQ_TYPE_SENSE_MASK;
            return 0;
        }
        const struct irq_domain_ops irq_domain_simple_ops = {
            .xlate = irq_domain_xlate_onetwocell,
        };"""
        validate_domain(eint, domain)
        for e,d in ((eint.replace("irq_domain_simple_ops","other"),domain),
                    (eint,domain.replace("intspec[1]","intspec[2]")),
                    (eint,domain.replace("return 0;","return intspec[3];"))):
            with self.assertRaises(ValueError):
                validate_domain(e,d)

if __name__ == "__main__":
    unittest.main()

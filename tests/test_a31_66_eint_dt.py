"""Strict negative tests for the EINT resource migration."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from a31_66_eint_dt import plan, PCTL, EINT, NAMES, STOCK_REG, STOCK_IRQ


class Fixture:
    def __init__(self):
        self.nodes = {
            "/": {"#address-cells": [2], "#size-cells": [2], "interrupt-parent": [1]},
            "/interrupt-controller": {"compatible": ["arm,gic-v3"], "phandle": [1],
                                      "#interrupt-cells": [4]},
            PCTL: {"compatible": ["mediatek,mt6768-pinctrl"], "reg-names": NAMES[:],
                   "reg": [v for i in range(9) for v in (0, 0x10002000 + i*0x200, 0, 0x200)],
                   "mediatek,eint": [0x32], "#interrupt-cells": [4]},
            EINT: {"compatible": ["mediatek,mt6983-eint"], "phandle": [0x32],
                   "reg": STOCK_REG[:], "interrupts": STOCK_IRQ + [0],
                   "mediatek,total-pin-number": [160]},
        }

    def cells(self, path, prop):
        return self.nodes[path][prop]

    def strings(self, path, prop):
        return self.nodes[path][prop]


class EintTests(unittest.TestCase):
    def test_expected_scope(self):
        f = Fixture()
        changes = plan(f)
        self.assertEqual(len(changes), 6)
        self.assertEqual(changes[0][3][-4:], STOCK_REG)
        self.assertEqual(changes[3][3], STOCK_IRQ + [0])
        self.assertEqual(f.nodes[PCTL]["#interrupt-cells"], [4])

    def test_reject_wrong_geometry(self):
        for path, prop, value in (
                (EINT, "reg", [0, 0x1000c000, 0, 0x1000]),
                (EINT, "interrupts", [0, 187, 4, 0]),
                (EINT, "interrupts", [0, 186, 4, 1]),
                (EINT, "mediatek,total-pin-number", [212]),
                (PCTL, "mediatek,eint", [0x33]),
                (PCTL, "reg", STOCK_REG * 9),
                (PCTL, "#interrupt-cells", [2]),
                (PCTL, "interrupts", [0, 186, 4, 0])):
            with self.subTest(path=path, prop=prop, value=value):
                f = Fixture()
                f.nodes[path][prop] = value
                with self.assertRaises(ValueError):
                    plan(f)


if __name__ == "__main__":
    unittest.main()

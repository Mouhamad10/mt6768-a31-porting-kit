import unittest
import struct
import tempfile
from pathlib import Path

from tools.a31_66_dtb_boot_deps import Fdt, audit, provider_map


class FakeFdt:
    def __init__(self, missing_clock=False):
        self.missing_clock = missing_clock
        self.nodes = {
            "/": ["intc", "clock", "pinctrl", "regulator", "mmc@11230000"],
            "/intc": [], "/clock": [],
            "/pinctrl": ["mmc-state"], "/pinctrl/mmc-state": [],
            "/regulator": ["vemc"], "/regulator/vemc": [],
            "/mmc@11230000": [],
        }
        self.cell_props = {
            ("/intc", "phandle"): [1],
            ("/clock", "phandle"): [2],
            ("/clock", "#clock-cells"): [1],
            ("/pinctrl/mmc-state", "phandle"): [3],
            ("/regulator/vemc", "phandle"): [4],
            ("/mmc@11230000", "clocks"): [99 if missing_clock else 2, 7],
            ("/mmc@11230000", "pinctrl-0"): [3],
            ("/mmc@11230000", "vmmc-supply"): [4],
            ("/mmc@11230000", "interrupt-parent"): [1],
            ("/mmc@11230000", "interrupts"): [109, 4],
        }
        self.string_props = {
            ("/intc", "compatible"): ["arm,gic-v3"],
            ("/clock", "compatible"): ["mediatek,mt6768-clk"],
            ("/pinctrl", "compatible"): ["mediatek,mt6768-pinctrl"],
            ("/regulator", "compatible"): ["regulator-fixed"],
            ("/mmc@11230000", "clock-names"): ["source"],
        }

    def children(self, node):
        return self.nodes[node]

    def cells(self, node, prop):
        key = (node, prop)
        if key not in self.cell_props:
            raise KeyError(key)
        return self.cell_props[key]

    def strings(self, node, prop):
        key = (node, prop)
        if key not in self.string_props:
            raise KeyError(key)
        return self.string_props[key]


class BootDependencyAuditTest(unittest.TestCase):
    def test_resolves_all_boot_providers(self):
        report = audit(FakeFdt())
        self.assertTrue(report["summary"]["pass"])
        self.assertEqual(4, report["summary"]["provider_count"])
        self.assertFalse(report["summary"]["physical_storage_verified"])

    def test_reports_missing_clock_provider(self):
        report = audit(FakeFdt(missing_clock=True))
        self.assertFalse(report["summary"]["pass"])
        # With the provider missing its #clock-cells stride is unknowable, so
        # both remaining cells are conservatively reported rather than hidden.
        self.assertEqual(["clocks:63", "clocks:7"], report["summary"]["failures"])


    def test_duplicate_phandles_rejected(self):
        fdt = FakeFdt()
        fdt.cell_props[("/regulator/vemc", "phandle")] = [2]
        with self.assertRaisesRegex(ValueError, "duplicate phandle"):
            audit(fdt)

    def test_clock_name_count_mismatch_rejected(self):
        fdt = FakeFdt()
        fdt.string_props[("/mmc@11230000", "clock-names")] = ["source", "hclk"]
        with self.assertRaisesRegex(ValueError, "clock-names count"):
            audit(fdt)

    def test_empty_pinctrl_rejected(self):
        fdt = FakeFdt()
        fdt.cell_props[("/mmc@11230000", "pinctrl-0")] = []
        with self.assertRaisesRegex(ValueError, "pinctrl-0 property is empty"):
            audit(fdt)

    def test_invalid_regulator_reference_count_rejected(self):
        fdt = FakeFdt()
        fdt.cell_props[("/mmc@11230000", "vmmc-supply")] = [4, 4]
        with self.assertRaisesRegex(ValueError, "one phandle"):
            audit(fdt)


    def test_exact_node_names_with_and_without_unit_address(self):
        def padded(data):
            return data + b"\0" * (-len(data) % 4)
        def token(value):
            return struct.pack(">I", value)
        def node(name, phandle):
            return (token(1) + padded(name.encode() + b"\0") +
                    struct.pack(">IIII", 3, 4, 0, phandle) + token(2))
        body = (token(1) + padded(b"\0") +
                node("gpio@10005000", 0x2d) + node("gpio", 0x157) +
                token(2) + token(9))
        strings = b"phandle\0"
        off_struct = 56
        off_strings = off_struct + len(body)
        header = struct.pack(">10I", 0xd00dfeed, off_strings + len(strings),
                             off_struct, off_strings, 40, 17, 16, 0,
                             len(strings), len(body))
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "fixture.dtb"
            file.write_bytes(header + b"\0" * 16 + body + strings)
            fdt = Fdt(file)
            self.assertEqual(fdt.cells("/gpio", "phandle"), [0x157])
            self.assertEqual(provider_map(fdt), {0x2d: "/gpio@10005000", 0x157: "/gpio"})


if __name__ == "__main__":
    unittest.main()

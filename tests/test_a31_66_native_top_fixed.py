import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from a31_66_native_top_fixed import resolve_ids

class SlotTests(unittest.TestCase):
    def test_preserve_fixed_slot(self):
        header = "#define CLK_TOP_CLK26M 0\n#define CLK_TOP_SYSPLL 0\n#define CLK_TOP_OTHER 1\n#define CLK_TOP_NR_CLK 2\n"
        fixed = [("CLK_TOP_CLK26M",)]
        factors = [("CLK_TOP_SYSPLL",), ("CLK_TOP_OTHER",)]
        self.assertEqual(resolve_ids(fixed, factors, header), ([factors[1]], [factors[0][0]]))
        with self.assertRaises(ValueError):
            resolve_ids(fixed, factors, header.replace("CLK_TOP_OTHER 1", "CLK_TOP_OTHER 0"))
        with self.assertRaises(ValueError):
            resolve_ids(fixed, factors, header.replace("CLK_TOP_SYSPLL 0", "CLK_TOP_SYSPLL 1"))
        with self.assertRaises(ValueError):
            resolve_ids(fixed, factors, header.replace("CLK_TOP_OTHER 1", "CLK_TOP_OTHER 2"))

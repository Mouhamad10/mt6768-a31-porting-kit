import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from a31_66_native_eint_desc import pin_map, validate_maps, debounce_table

class TestDescriptor(unittest.TestCase):
    def test_map(self):
        source = """static const struct mtk_pin_desc mtk_pins_mt6768[] = {
        MTK_PIN(0, "GPIO0", MTK_EINT_FUNCTION(0, 0), DRV_GRP4),
        MTK_PIN(1, "GPIO1", MTK_EINT_FUNCTION(NO_EINT_SUPPORT, NO_EINT_SUPPORT), DRV_GRP4),
        };"""
        self.assertEqual(pin_map(source), {0:(0,0),1:None})
        self.assertEqual(pin_map(source.replace("        };", "};")), {0:(0,0),1:None})
        self.assertEqual(pin_map(source.replace("        };", "\t};")), {0:(0,0),1:None})
        for bad in (source.replace("GPIO1","GPIO2"),
                    source.replace("MTK_EINT_FUNCTION(0, 0)","OTHER(0,0)"),
                    source.replace("};", ""),
                    source + "\n" + source):
            with self.assertRaises(ValueError):
                pin_map(bad)

    def test_geometry(self):
        stock = {i: ((0,i) if i < 113 else None) for i in range(187)}
        for gpio,line in zip(range(180,187), (144,145,147,148,149,150,151)):
            stock[gpio] = (0,line)
        self.assertEqual(validate_maps(stock, stock.copy(), 160), 120)
        for bad,lines in (({**stock, 186:(0,159)},160), (stock,212), ({**stock, 186:(0,144)},160)):
            with self.assertRaises(ValueError):
                validate_maps(stock,bad,lines)
        for line in (152,160,212,144):
            invalid = {**stock, 186:(0,line)}
            with self.assertRaises(ValueError):
                validate_maps(invalid,invalid,160)

    def test_debounce(self):
        text = "static const unsigned int debounce_time[] = {156,313,625,1250,20000,40000,80000,160000,320000,640000};"
        self.assertEqual(len(debounce_table(text)),10)
        with self.assertRaises(ValueError):
            debounce_table(text.replace("640000","650000"))

if __name__ == "__main__":
    unittest.main()

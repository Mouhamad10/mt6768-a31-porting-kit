import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from a31_66_clock_abi import EXPECTED_QUARANTINED, FUNCTIONS, STRUCTS, compare


class ClockContractTests(unittest.TestCase):
    def test_reviewed_quarantine_contract_names_are_strict(self):
        self.assertEqual(
            EXPECTED_QUARANTINED,
            FUNCTIONS + ('mtk_gate', 'mtk_mux', 'mtk_pll_data', 'mtk_fixed_factor'),
        )

    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / 'a', Path(tmp) / 'b'
            a.mkdir(); b.mkdir()
            fixture = '\n'.join([f'int {name}(int a);' for name in FUNCTIONS] +
                                [f'struct {name} {{ int a; int b; }};' for name in STRUCTS])
            (a / 'clk-mtk.h').write_text(fixture)
            (b / 'clk-mtk.h').write_text(fixture.replace('int a;', 'int /* ignored */ a;'))
            self.assertEqual(compare(a, b)['status'], 'source_contract_match')
            self.assertFalse(compare(a, b)['runtime_abi_verified'])
            for changed in (fixture.replace('mtk_clk_register_gates(int a)', 'mtk_clk_register_gates(long a)'),
                            fixture.replace('struct mtk_gate { int a; int b; };', 'struct mtk_gate { int b; int a; };'),
                            fixture.replace('int mtk_alloc_clk_data(int a);', ''),
                            fixture + '\nint mtk_alloc_clk_data(int a);'):
                (b / 'clk-mtk.h').write_text(changed)
                self.assertEqual(compare(a, b)['status'], 'blocked')


if __name__ == '__main__':
    unittest.main()

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from a31_66_dynamic_reservation import feasible_ranges


class DynamicReservationTests(unittest.TestCase):
    def test_fixed_exclusion(self):
        self.assertEqual(feasible_ranges(0x1000, 0x1000,
            [(0x1000, 0x9000)], [(0x3000, 0x5000)]),
            [(0x1000, 0x3000), (0x5000, 0x9000)])

    def test_alignment_and_allowed_range(self):
        self.assertEqual(feasible_ranges(0x1000, 0x2000,
            [(0x1000, 0x9000)], [], [(0x2100, 0x5000)]),
            [(0x4000, 0x5000)])

    def test_no_fit(self):
        self.assertEqual(feasible_ranges(0x2000, 0x1000,
            [(0x1000, 0x4000)], [(0x2000, 0x3000)]), [])

    def test_empty_allowed_ranges(self):
        self.assertEqual(feasible_ranges(1, 1, [(0, 4096)], [], []), [])

    def test_invalid_inputs(self):
        for size, alignment in [(0, 1), (1, 0), (1, 3)]:
            with self.subTest(size=size, alignment=alignment):
                with self.assertRaises(ValueError):
                    feasible_ranges(size, alignment, [(0, 4096)], [])
        with self.assertRaises(ValueError):
            feasible_ranges(1, 1, [(0, 2**64 + 1)], [])

    def test_multiple_banks(self):
        self.assertEqual(feasible_ranges(4096, 4096,
            [(0, 4096), (8192, 12288)], []),
            [(0, 4096), (8192, 12288)])


if __name__ == "__main__":
    unittest.main()

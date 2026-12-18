import unittest

from a31_66_dynamic_reservation import feasible_ranges


class DynamicReservationTests(unittest.TestCase):

    def test_valid_allocation(self):
        self.assertEqual(
            feasible_ranges(
                0x1000, 0x1000,
                [(0x40000000, 0x40010000)], []
            ),
            [(0x40000000, 0x40010000)]
        )

    def test_fixed_region(self):
        self.assertEqual(
            feasible_ranges(
                0x1000, 0x1000,
                [(0x1000, 0x5000)],
                [(0x2000, 0x4000)]
            ),
            [(0x1000, 0x2000), (0x4000, 0x5000)]
        )

    def test_no_space(self):
        self.assertEqual(
            feasible_ranges(
                0x5000, 0x1000,
                [(0x1000, 0x5000)], []
            ),
            []
        )

    def test_alignment(self):
        self.assertEqual(
            feasible_ranges(
                0x1000, 0x1000,
                [(0x1100, 0x5000)], []
            ),
            [(0x2000, 0x5000)]
        )

    def test_alloc_ranges(self):
        self.assertEqual(
            feasible_ranges(
                0x1000, 0x1000,
                [(0x1000, 0x9000)], [],
                [(0x3000, 0x6000)]
            ),
            [(0x3000, 0x6000)]
        )

    def test_invalid_alignment(self):
        with self.assertRaises(ValueError):
            feasible_ranges(
                4096, 3000, [(0, 8192)], []
            )

    def test_invalid_size(self):
        with self.assertRaises(ValueError):
            feasible_ranges(
                0, 4096, [(0, 8192)], []
            )


if __name__ == "__main__":
    unittest.main()

import unittest
from a31_66_a315f_placement import configure, verify


class Placement(unittest.TestCase):
    def test_exact_source(self):
        line = "  .quad 0 // Image load offset from start of RAM, little-endian\n"
        self.assertEqual(configure(line), line.replace("0 ", "0x80000 "))
        for bad in ("", line * 2, configure(line)):
            self.assertRaises(ValueError, configure, bad)

    def test_reject_zero_offset(self):
        image = bytearray(64)
        image[16] = 64
        image[56:60] = b"ARMd"
        self.assertRaisesRegex(ValueError, "load offset", verify, image, b"", "")


if __name__ == "__main__":
    unittest.main()

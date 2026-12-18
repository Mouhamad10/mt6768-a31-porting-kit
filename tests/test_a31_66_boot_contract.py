import json
import tempfile
import unittest
from pathlib import Path

from tools.a31_66_boot_contract import audit


class BootContractTest(unittest.TestCase):
    def setUp(self):
        self.contract = {
            "device": ["SM-A315F"],
            "stock_firmware": {"build": "A315FXXS5DXB1"},
            "packaging_reference": {"revision": "pinned"},
            "expected": {
                "BOARD_BOOT_HEADER_VERSION": 2,
                "BOARD_BOOT_HEADER_SIZE": 1660,
                "BOARD_KERNEL_BASE": "0x40078000",
                "BOARD_KERNEL_PAGESIZE": 2048,
                "BOARD_KERNEL_OFFSET": "0x00008000",
                "BOARD_RAMDISK_OFFSET": "0x07c08000",
                "BOARD_KERNEL_SECOND_OFFSET": "0x00e88000",
                "BOARD_KERNEL_TAGS_OFFSET": "0x0bc08000",
                "BOARD_DTB_OFFSET": "0x0bc08000",
                "BOARD_BOOTIMAGE_PARTITION_SIZE": 33554432,
                "board_id": "SRPTA24B001",
                "samsung_trailer": "SEANDROIDENFORCE",
            },
            "boundaries": {
                "stock_boot_binary_required_before_packaging": True,
                "stock_dtb_table_required_before_packaging": True,
            },
        }
        self.board = "\n".join(
            f"{key} := {value}" for key, value in self.contract["expected"].items()
            if key not in {"board_id", "samsung_trailer"}
        ) + '\nBOARD_MKBOOTIMG_ARGS := --board "SRPTA24B001"\n'
        self.bootimg = 'echo -n "SEANDROIDENFORCE" >> output\n'

    def test_matching_reference_passes_without_boot_claim(self):
        result = audit(self.contract, self.board, self.bootimg)
        self.assertEqual("pass", result["status"])
        self.assertFalse(result["safety"]["stock_boot_binary_present"])
        self.assertIn("no boot image created", result["claim"])

    def test_packaging_mismatch_is_fatal(self):
        result = audit(
            self.contract,
            self.board.replace("BOARD_KERNEL_PAGESIZE := 2048",
                               "BOARD_KERNEL_PAGESIZE := 4096"),
            self.bootimg,
        )
        self.assertEqual("fail", result["status"])
        self.assertTrue(any("BOARD_KERNEL_PAGESIZE" in e for e in result["errors"]))


if __name__ == "__main__":
    unittest.main()

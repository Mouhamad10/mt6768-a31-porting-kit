import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "tools" / "system_capacity_audit.py"
SPEC = importlib.util.spec_from_file_location("system_capacity_audit", MODULE)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class SystemCapacityAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.image = self.root / "system.img"
        self.image.write_bytes(b"x" * 1000)

    def tearDown(self):
        self.temp.cleanup()

    def profile(self, limit=1200, verified=True):
        return {
            "profiles": {
                "SM-A315F": {
                    "system_partition_limit_bytes": limit,
                    "capacity_verified": verified,
                    "capacity_source": "Samsung FUS A315FXXS5DXB1 LP metadata",
                    "vendor_base": "Samsung Android 12 / A315FXXS5DXB1",
                    "super_partition_size_bytes": 6794772480,
                    "super_allocated_partition_bytes": 6200852480,
                    "super_unallocated_bytes": 593920000,
                    "system_partition_resize_status": "not_verified",
                }
            }
        }

    def test_image_fits_verified_partition(self):
        result = audit.assess(self.image, self.profile(limit=1200))
        self.assertEqual(result["status"], "PASS_FIT")
        self.assertTrue(result["flash_ready"])
        self.assertEqual(result["headroom_bytes"], 200)

    def test_oversize_image_is_not_flash_ready(self):
        result = audit.assess(self.image, self.profile(limit=900))
        self.assertEqual(result["status"], "BLOCKED_OVERSIZE")
        self.assertFalse(result["flash_ready"])
        self.assertEqual(result["oversize_bytes"], 100)

    def test_unverified_capacity_fails_closed(self):
        result = audit.assess(self.image, self.profile(limit=1200, verified=False))
        self.assertEqual(result["status"], "CAPACITY_UNVERIFIED")
        self.assertIsNone(result["fits_current_system_partition"])
        self.assertFalse(result["flash_ready"])

    def test_zero_or_boolean_limit_is_not_accepted(self):
        for invalid in (0, True, "1200", None):
            with self.subTest(invalid=invalid):
                result = audit.assess(self.image, self.profile(limit=invalid))
                self.assertEqual(result["status"], "CAPACITY_UNVERIFIED")
                self.assertFalse(result["flash_ready"])


if __name__ == "__main__":
    unittest.main()

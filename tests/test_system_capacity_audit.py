import importlib.util
import tempfile
import unittest
from unittest.mock import patch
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
                    "system_partition_group": "main",
                    "system_partition_group_maximum_size_bytes": 6790578176,
                    "super_group_allocated_partition_bytes": 6200852480,
                    "super_partition_alignment_bytes": 1048576,
                    "system_partition_resize_status": "stock_FUS_LP_main_group_has_589725696_bytes_headroom; live_device_LP_metadata_not_verified",
                }
            }
        }

    def test_image_fits_verified_partition(self):
        result = audit.assess(self.image, self.profile(limit=1200))
        self.assertEqual(result["status"], "PASS_FIT")
        self.assertTrue(result["capacity_gate_passed"])
        self.assertFalse(result["flash_ready"])
        self.assertEqual("NOT_ESTABLISHED_CAPACITY_AUDIT_ONLY", result["flash_readiness_status"])
        self.assertEqual(result["headroom_bytes"], 200)

    def test_oversize_image_is_not_flash_ready(self):
        result = audit.assess(self.image, self.profile(limit=900))
        self.assertEqual(result["status"], "BLOCKED_OVERSIZE")
        self.assertFalse(result["flash_ready"])
        self.assertEqual(result["oversize_bytes"], 100)

    def test_resize_candidate_within_group_headroom_is_not_flash_ready(self):
        result = audit.assess(self.image, self.profile(limit=900))
        self.assertEqual(result["status"], "BLOCKED_OVERSIZE")
        self.assertTrue(result["system_partition_resize_candidate_fits_stock_group"])
        self.assertEqual(result["system_partition_resize_candidate_bytes"], 1048576)
        self.assertEqual(result["system_partition_resize_growth_bytes"], 1047676)
        self.assertEqual(result["system_partition_group_headroom_after_resize_bytes"], 589725696 - 1047676)
        self.assertEqual(
            result["system_partition_resize_candidate_status"],
            "STOCK_GROUP_HEADROOM_SUFFICIENT_LIVE_DEVICE_CONFIRMATION_REQUIRED",
        )
        self.assertFalse(result["flash_ready"])

    def test_exact_a315f_oneui95_resize_candidate_math(self):
        with self.image.open("r+b") as stream:
            stream.truncate(4556623872)
        profile = self.profile(limit=4282175488)
        with patch.object(audit, "sha256_file", return_value="0" * 64):
            result = audit.assess(self.image, profile)
        self.assertEqual(274448384, result["oversize_bytes"])
        self.assertEqual(4557111296, result["system_partition_resize_candidate_bytes"])
        self.assertEqual(274935808, result["system_partition_resize_growth_bytes"])
        self.assertEqual(589725696, result["system_partition_group_headroom_bytes"])
        self.assertEqual(314789888, result["system_partition_group_headroom_after_resize_bytes"])
        self.assertTrue(result["system_partition_resize_candidate_fits_stock_group"])
        self.assertFalse(result["flash_ready"])

    def test_resize_candidate_fails_when_group_headroom_is_insufficient(self):
        profile = self.profile(limit=900)
        profile["profiles"]["SM-A315F"]["system_partition_group_maximum_size_bytes"] = 6200852480
        result = audit.assess(self.image, profile)
        self.assertFalse(result["system_partition_resize_candidate_fits_stock_group"])
        self.assertEqual(result["system_partition_resize_candidate_status"], "INSUFFICIENT_STOCK_GROUP_HEADROOM")
        self.assertFalse(result["flash_ready"])

    def test_exact_fus_lp_report_overrides_static_profile_values(self):
        with self.image.open("r+b") as stream:
            stream.truncate(4556623872)
        profile = self.profile(limit=999)
        lp_report = {
            "status": "PASS",
            "metadata_slot": 0,
            "input": {"sha256": "5d041ddb7313b76b4efd7c80642ed6a188f4ab4e2ae2c4359c04128b0017a68f"},
            "available_partitions": [
                {"name": "system", "group_name": "main", "size_bytes": 4282175488},
            ],
            "capacity_analysis": {
                "groups": [
                    {"name": "main", "maximum_size_bytes": 6790578176,
                     "allocated_partition_bytes": 6200852480,
                     "remaining_within_group_bytes": 589725696},
                ],
                "total_allocated_partition_bytes": 6200852480,
                "unallocated_backing_bytes_upper_bound": 593920000,
                "resize_permission_established": False,
            },
            "backing_block_device": {"size_bytes": 6794772480, "alignment_bytes": "1048576"},
        }
        with patch.object(audit, "sha256_file", return_value="0" * 64):
            result = audit.assess(self.image, profile, lp_report=lp_report)
        self.assertEqual(4282175488, result["system_partition_limit_bytes"])
        self.assertEqual(4282175488, result["lp_reference_system_partition_limit_bytes"])
        self.assertEqual(6790578176, result["system_partition_group_maximum_size_bytes"])
        self.assertEqual(589725696, result["system_partition_group_headroom_bytes"])
        self.assertEqual(4557111296, result["system_partition_resize_candidate_bytes"])
        self.assertEqual(314789888, result["system_partition_group_headroom_after_resize_bytes"])
        self.assertEqual("5d041ddb7313b76b4efd7c80642ed6a188f4ab4e2ae2c4359c04128b0017a68f", result["lp_super_image_sha256"])
        self.assertFalse(result["stock_lp_resize_permission_established"])
        self.assertFalse(result["flash_ready"])

    def test_operator_supplied_system_limit_overrides_stock_fus_reference(self):
        profile = self.profile(limit=900)
        result = audit.assess(
            self.image, profile, system_partition_limit_bytes=1200
        )
        self.assertEqual("PASS_FIT", result["status"])
        self.assertTrue(result["capacity_gate_passed"])
        self.assertEqual(1200, result["system_partition_limit_bytes"])
        self.assertEqual(900, result["lp_reference_system_partition_limit_bytes"])
        self.assertEqual(
            "operator_supplied_not_independently_verified",
            result["capacity_evidence_level"],
        )
        self.assertEqual(
            "NOT_CALCULATED_OPERATOR_LIMIT_DOES_NOT_AUTHORIZE_RESIZE",
            result["system_partition_resize_candidate_status"],
        )
        self.assertIsNone(result["system_partition_resize_candidate_bytes"])
        self.assertFalse(result["flash_ready"])

    def test_operator_supplied_system_limit_can_still_block_oversize(self):
        result = audit.assess(
            self.image, self.profile(), system_partition_limit_bytes=900
        )
        self.assertEqual("BLOCKED_OVERSIZE", result["status"])
        self.assertEqual(100, result["oversize_bytes"])
        self.assertFalse(result["capacity_gate_passed"])
        self.assertFalse(result["flash_ready"])

    def test_invalid_operator_supplied_system_limit_is_rejected(self):
        for invalid in (0, -1, True, "1200"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    audit.assess(
                        self.image, self.profile(),
                        system_partition_limit_bytes=invalid,
                    )

    def test_invalid_lp_report_is_rejected_instead_of_falling_back(self):
        with self.assertRaises(ValueError):
            audit.assess(self.image, self.profile(), lp_report={"status": "FAIL"})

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

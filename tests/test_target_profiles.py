import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROFILES = json.loads((ROOT / "gsi" / "target_profiles.json").read_text(encoding="utf-8"))


class TargetProfileTests(unittest.TestCase):
    def test_repository_target_is_explicit_a315f(self):
        profile = PROFILES["profiles"]["SM-A315F"]
        self.assertEqual("MT6768", profile["soc"])
        self.assertEqual("A315FXXS5DXB1", profile["vendor_base"].split(" / ")[-1])
        self.assertEqual("merged_under_system", profile["system_ext_layout"])

    def test_a315f_capacity_is_not_fabricated(self):
        profile = PROFILES["profiles"]["SM-A315F"]
        self.assertIsNone(profile["system_partition_limit_bytes"])
        self.assertFalse(profile["capacity_verified"])

    def test_a315g_partition_capacity_conflict_is_retained(self):
        profile = PROFILES["profiles"]["SM-A315G"]
        self.assertEqual([5988556800, 5995782144], profile["system_partition_limit_candidates_bytes"])
        self.assertFalse(profile["capacity_verified"])

    def test_profile_policy_requires_verified_capacity_for_flash_ready(self):
        policy = PROFILES["policy"]
        self.assertTrue(policy["never_infer_capacity_from_output_image_size"])
        self.assertTrue(policy["flash_ready_requires_verified_capacity"])


if __name__ == "__main__":
    unittest.main()

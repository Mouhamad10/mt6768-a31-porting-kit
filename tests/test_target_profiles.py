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

    def test_a315f_erofs_support_is_evidence_backed_and_not_runtime_claimed(self):
        profile = PROFILES["profiles"]["SM-A315F"]
        erofs = profile["erofs_support"]
        self.assertEqual("CONFIG_EROFS_FS=y", erofs["filesystem"])
        self.assertEqual("CONFIG_EROFS_FS_ZIP=y", erofs["compressed_filesystem"])
        self.assertEqual("CONFIG_EROFS_FS_XATTR=y", erofs["xattrs"])
        self.assertIn("legacy VLE compression inode layout", erofs["source_formats"])
        self.assertIn("flat compression inode layout", erofs["source_formats"])
        evidence = profile["kernel_source_evidence"]
        self.assertEqual("7094c6dc05cfe30576d0f01bf0109bcc1c369ed5", evidence["commit_sha"])
        self.assertEqual("A315FXXS5DXB1", evidence["branch"])
        self.assertEqual("LZ4", erofs["decompressor"])
        self.assertFalse(erofs["a31_kernel_runtime_mount_test"])
        self.assertEqual("source_and_defconfig_only", erofs["evidence_status"])

    def test_a31_openwrt_kernel_candidate_is_operator_reported_not_android_tested(self):
        profile = PROFILES["profiles"]["SM-A315F"]
        candidate = profile["kernel_candidate"]
        self.assertEqual("4.14.357", candidate["version"])
        self.assertEqual("5.15", candidate["reported_bpf_backport"])
        self.assertEqual("openwrt_only", candidate["runtime_test_status"])
        self.assertFalse(candidate["android_device_tested"])
        self.assertIn("not the OpenWrt 4.14.357 candidate",
                      profile["kernel_source_evidence"]["applies_to"])

    def test_a315f_netlink_xperm_kernel_capability_is_verified_absent(self):
        profile = PROFILES["profiles"]["SM-A315F"]
        feature = profile["kernel_selinux_capabilities"]
        self.assertFalse(feature["nlmsg_xperm_supported"])
        self.assertEqual("verified_absent_in_checked_target_kernel_source", feature["status"])
        self.assertTrue(any(item["path"] == "security/selinux/ss/services.c"
                            for item in feature["evidence"]))

    def test_a315f_capacity_is_verified_from_exact_firmware_lp_metadata(self):
        profile = PROFILES["profiles"]["SM-A315F"]
        self.assertEqual(4282175488, profile["system_partition_limit_bytes"])
        self.assertTrue(profile["capacity_verified"])
        self.assertEqual(6794772480, profile["super_partition_size_bytes"])
        self.assertEqual(593920000, profile["super_unallocated_bytes"])
        self.assertIn("A315FXXS5DXB1", profile["capacity_source"])
        self.assertEqual("main", profile["system_partition_group"])
        self.assertEqual(6790578176, profile["system_partition_group_maximum_size_bytes"])
        self.assertEqual(6200852480, profile["super_group_allocated_partition_bytes"])
        self.assertEqual(589725696, profile["super_group_headroom_bytes"])
        self.assertEqual(1048576, profile["super_partition_alignment_bytes"])
        self.assertIn("live_device_LP_metadata_not_verified", profile["system_partition_resize_status"])

    def test_a315f_stock_vendor_reference_is_exact_target_variant(self):
        profile = PROFILES["profiles"]["SM-A315F"]["stock_vendor_reference"]
        self.assertEqual("A315F", profile["vendor_variant"])
        self.assertEqual("samsung/a31xx/a31:12/SP1A.210812.016/A315FXXS5DXB1:user/release-keys",
                         profile["vendor_fingerprint"])
        self.assertEqual("c0d3aabef74ae2d0562e172e721dbe7961a3227804b38bee81d3d931d20060e6",
                         profile["vendor_image_sha256"])
        self.assertFalse(profile["automatic_vendor_mutation_allowed"])

    def test_a315g_partition_capacity_conflict_is_retained(self):
        profile = PROFILES["profiles"]["SM-A315G"]
        self.assertEqual([5988556800, 5995782144], profile["system_partition_limit_candidates_bytes"])
        self.assertFalse(profile["capacity_verified"])

    def test_a315f_system_ext_merge_prefix_is_evidence_backed_and_manual_only(self):
        profile = PROFILES["profiles"]["SM-A315F"]
        merge = profile["system_ext_merge"]
        self.assertEqual(merge["target_relative_prefix"], "system_ext")
        self.assertIn("source.android.com", merge["placement_source"])
        self.assertFalse(merge["automatic_merge_allowed"])
        self.assertIn("VINTF manifest", " ".join(merge["required_checks"]))

    def test_profile_policy_requires_verified_capacity_for_flash_ready(self):
        policy = PROFILES["policy"]
        self.assertTrue(policy["never_infer_capacity_from_output_image_size"])
        self.assertTrue(policy["flash_ready_requires_verified_capacity"])
        self.assertTrue(policy["flash_ready_requires_image_size_le_partition_limit"])
        self.assertTrue(policy["logical_partition_resize_requires_group_limit_verification"])


if __name__ == "__main__":
    unittest.main()

import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from tools.system_ext_merge_audit import audit


class SystemExtMergeAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.system = self.root / "system"
        self.system_ext = self.root / "system_ext"
        self.system.mkdir()
        self.system_ext.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_new_entries_are_planned_without_modifying_inputs(self):
        (self.system_ext / "etc" / "init").mkdir(parents=True)
        payload = self.system_ext / "etc" / "init" / "service.rc"
        payload.write_text("service test /system/bin/test\n")
        before = payload.read_bytes()
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertEqual(report["status"], "AUDIT_ONLY_NOT_APPLIED")
        self.assertGreaterEqual(report["planned_new_entries"], 2)
        self.assertEqual(report["blocking_conflict_count"], 0)
        self.assertFalse(report["automatic_apply_allowed"])
        self.assertFalse((self.system / "system_ext").exists())
        self.assertEqual(payload.read_bytes(), before)

    def test_different_file_content_is_a_blocking_conflict(self):
        src = self.system_ext / "lib64"
        dst = self.system / "system_ext" / "lib64"
        src.mkdir(parents=True)
        dst.mkdir(parents=True)
        (src / "libsample.so").write_bytes(b"source")
        (dst / "libsample.so").write_bytes(b"target")
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertGreater(report["blocking_conflict_count"], 0)
        self.assertTrue(any(x["reason"] == "file content differs" for x in report["blocking_conflicts"]))

    def test_identical_file_is_not_a_content_conflict(self):
        src = self.system_ext / "bin"
        dst = self.system / "system_ext" / "bin"
        src.mkdir(parents=True)
        dst.mkdir(parents=True)
        source_file = src / "tool"
        dest_file = dst / "tool"
        source_file.write_bytes(b"same")
        dest_file.write_bytes(b"same")
        os.chmod(dest_file, source_file.stat().st_mode & 0o7777)
        os.utime(dest_file, ns=(source_file.stat().st_atime_ns, source_file.stat().st_mtime_ns))
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertFalse(any(x["path"] == "bin/tool" for x in report["blocking_conflicts"]))
        self.assertTrue(any(x["source"] == "bin/tool" and x["action"] == "already_identical" for x in report["plan"]))

    def test_symlink_at_merge_prefix_is_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.system / "system_ext").symlink_to(outside, target_is_directory=True)
        (self.system_ext / "etc").mkdir()
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertGreater(report["blocking_conflict_count"], 0)
        self.assertTrue(any("symlink" in x["reason"] for x in report["blocking_conflicts"]))

    def test_duplicate_vintf_hal_is_reported_for_review(self):
        for root, version in ((self.system, "2.4"), (self.system_ext, "2.5")):
            vintf = root / "etc" / "vintf"
            vintf.mkdir(parents=True)
            (vintf / "manifest.xml").write_text(
                f'<manifest version="1.0"><hal format="hidl"><name>android.hardware.camera.provider</name>'
                f'<transport>hwbinder</transport><version>{version}</version><interface><name>ICameraProvider</name>'
                '<instance>legacy/0</instance></interface></hal></manifest>'
            )
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertEqual(report["duplicate_vintf_count"], 1)
        self.assertEqual(report["merge_readiness"], "REVIEW_REQUIRED")
        self.assertFalse(report["automatic_apply_allowed"])

    def test_existing_merged_system_ext_vintf_is_included_in_duplicate_scan(self):
        source = self.system_ext / "etc" / "vintf"
        target = self.system / "system_ext" / "etc" / "vintf"
        source.mkdir(parents=True)
        target.mkdir(parents=True)
        xml = (
            '<manifest version="1.0"><hal format="hidl"><name>android.hardware.audio</name>'
            '<transport>hwbinder</transport><version>7.1</version><interface><name>IDevicesFactory</name>'
            '<instance>default</instance></interface></hal></manifest>'
        )
        (source / "manifest.xml").write_text(xml)
        (target / "manifest.xml").write_text(xml)
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertEqual(report["duplicate_vintf_count"], 1)
        self.assertTrue(any(item["path"].startswith("system_ext/etc/vintf") for item in report["duplicate_vintf"][0]["system"]))

    def test_profile_must_confirm_merged_system_ext_layout(self):
        profile = self.root / "profile.json"
        profile.write_text(json.dumps({"profiles": {"SM-A315F": {"system_ext_layout": "separate_partition"}}}))
        with self.assertRaisesRegex(ValueError, "does not declare system_ext merged under system"):
            audit(self.system, self.system_ext, "system_ext", profile, "SM-A315F")

    def test_aosp_compatibility_symlink_is_manual_review_not_followed(self):
        (self.system_ext / "etc").mkdir()
        (self.system_ext / "etc" / "init.rc").write_text("on boot\\n")
        (self.system / "system_ext").symlink_to("/system_ext")
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertEqual(report["blocking_conflict_count"], 0)
        self.assertEqual(report["merge_readiness"], "REVIEW_REQUIRED")
        actions = {item["action"] for item in report["plan"]}
        self.assertIn("replace_compat_symlink_review", actions)
        self.assertIn("copy_new_after_manual_symlink_replacement", actions)
        self.assertTrue((self.system / "system_ext").is_symlink())
        self.assertEqual(os.readlink(self.system / "system_ext"), "/system_ext")

    def test_host_without_selinux_lsm_marks_label_audit_incomplete(self):
        with patch("tools.system_ext_merge_audit._selinux_lsm_available", return_value=False):
            report = audit(self.system, self.system_ext, "system_ext")
        self.assertFalse(report["host_selinux_lsm_available"])
        self.assertGreater(report["xattr_audit_incomplete_count"], 0)
        self.assertIn("incomplete_xattr_audit", report["merge_readiness_reasons"])
        self.assertFalse(report["automatic_apply_allowed"])

    def test_external_hardlink_is_a_blocking_merge_condition(self):
        outside = self.root / "outside"
        outside.write_text("linked")
        (self.system_ext / "linked").hardlink_to(outside)
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertEqual(report["source_external_hardlink_count"], 1)
        self.assertGreater(report["blocking_conflict_count"], 0)
        self.assertEqual(report["merge_readiness"], "BLOCKED")
        self.assertTrue(any("hardlinks outside" in item["reason"] for item in report["blocking_conflicts"]))

    def test_absolute_source_symlink_is_reviewed_not_copied(self):
        (self.system_ext / "bin").mkdir()
        (self.system_ext / "bin" / "tool").symlink_to("/system/bin/tool")
        report = audit(self.system, self.system_ext, "system_ext")
        item = next(item for item in report["plan"] if item["source"] == "bin/tool")
        self.assertEqual(item["action"], "symlink_review")
        self.assertTrue(item["escapes_source"])

    def test_target_file_contexts_evidence_is_reported_and_requires_review(self):
        contexts = self.system / "etc" / "selinux"
        contexts.mkdir(parents=True)
        (contexts / "plat_file_contexts").write_text("/system_ext(/.*)? u:object_r:system_file:s0\\n")
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertTrue(report["target_file_contexts"][0]["mentions_system_ext"])
        self.assertIn("file_contexts_mapping_requires_semantic_validation", report["merge_readiness_reasons"])
        self.assertEqual(report["merge_readiness"], "REVIEW_REQUIRED")

    def test_profile_prefix_must_match_a31_evidence(self):
        profile = pathlib.Path(__file__).resolve().parents[1] / "gsi" / "target_profiles.json"
        with self.assertRaisesRegex(ValueError, "does not match"):
            audit(self.system, self.system_ext, "wrong_prefix", profile, "SM-A315F")

    def test_unsafe_target_prefix_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "clean relative path"):
            audit(self.system, self.system_ext, "../vendor")


if __name__ == "__main__":
    unittest.main()

import json
import os
import pathlib
import sys
import tempfile
import unittest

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
        for root in (self.system, self.system_ext):
            vintf = root / "etc" / "vintf"
            vintf.mkdir(parents=True)
            (vintf / "manifest.xml").write_text(
                '<manifest version="1.0"><hal format="hidl"><name>android.hardware.camera.provider</name>'
                '<transport>hwbinder</transport><version>2.4</version><interface><name>ICameraProvider</name>'
                '<instance>legacy/0</instance></interface></hal></manifest>'
            )
        report = audit(self.system, self.system_ext, "system_ext")
        self.assertEqual(report["duplicate_vintf_count"], 1)
        self.assertFalse(report["automatic_apply_allowed"])

    def test_profile_must_confirm_merged_system_ext_layout(self):
        profile = self.root / "profile.json"
        profile.write_text(json.dumps({"profiles": {"SM-A315F": {"system_ext_layout": "separate_partition"}}}))
        with self.assertRaisesRegex(ValueError, "does not declare system_ext merged under system"):
            audit(self.system, self.system_ext, "system_ext", profile, "SM-A315F")

    def test_unsafe_target_prefix_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "clean relative path"):
            audit(self.system, self.system_ext, "../vendor")


if __name__ == "__main__":
    unittest.main()

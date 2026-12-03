import json
import pathlib
import tempfile
import unittest

from tools.system_ext_merge_plan import build_plan

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROFILES = json.loads((ROOT / "gsi" / "target_profiles.json").read_text(encoding="utf-8"))


class SystemExtMergePlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.source = self.root / "system_ext"
        self.target = self.root / "system"
        self.source.mkdir()
        self.target.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def plan(self):
        return build_plan(self.source, self.target, PROFILES, "SM-A315F")

    def test_missing_target_paths_are_candidates_but_never_auto_applied(self):
        (self.source / "etc").mkdir()
        (self.source / "etc" / "build.prop").write_text("ro.test=system_ext\n")
        before = (self.source / "etc" / "build.prop").read_bytes()
        report = self.plan()
        self.assertEqual(report["status"], "REVIEW_REQUIRED")
        self.assertFalse(report["automatic_apply_allowed"])
        self.assertEqual(report["target_relative_prefix"], "system_ext")
        self.assertEqual(report["summary"]["copy_candidate"], 1)
        self.assertFalse((self.target / "system_ext").exists())
        self.assertEqual((self.source / "etc" / "build.prop").read_bytes(), before)

    def test_different_content_collision_blocks_plan(self):
        source_file = self.source / "etc" / "vintf"
        source_file.mkdir(parents=True)
        (source_file / "manifest.xml").write_text("<manifest/>")
        target_file = self.target / "system_ext" / "etc" / "vintf"
        target_file.mkdir(parents=True)
        (target_file / "manifest.xml").write_text("<manifest version='2'/>")
        report = self.plan()
        self.assertEqual(report["status"], "BLOCKED")
        self.assertGreater(report["summary"]["conflict"], 0)

    def test_aosp_compatibility_symlink_is_reviewed_not_followed(self):
        (self.source / "bin").mkdir()
        (self.source / "bin" / "payload").write_text("safe")
        (self.target / "system_ext").symlink_to("/system_ext")
        report = self.plan()
        self.assertEqual(report["status"], "REVIEW_REQUIRED")
        self.assertTrue(report["target_prefix_compat_symlink"]["present"])
        self.assertEqual(report["target_prefix_compat_symlink"]["action"], "MANUAL_REPLACEMENT_REVIEW")
        self.assertEqual(report["summary"]["blocked_parent_symlink"], 0)

    def test_source_symlinks_are_reported_for_relocation_review(self):
        (self.source / "bin").mkdir()
        (self.source / "bin" / "tool").symlink_to("/system/bin/tool")
        report = self.plan()
        self.assertEqual(report["status"], "REVIEW_REQUIRED")
        self.assertEqual(report["summary"]["symlink_review"], 1)
        self.assertTrue(report["source_symlinks"][0]["escapes_source"])

    def test_external_hardlink_blocks_plan(self):
        outside = self.root / "outside"
        outside.write_text("linked")
        (self.source / "linked").hardlink_to(outside)
        report = self.plan()
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(report["source_external_hardlinks"])

    def test_separate_system_ext_partition_profile_is_rejected(self):
        profile_data = json.loads(json.dumps(PROFILES))
        profile_data["profiles"]["SM-A315F"]["logical_partitions"].append("system_ext")
        with self.assertRaisesRegex(ValueError, "separate system_ext partition"):
            build_plan(self.source, self.target, profile_data, "SM-A315F")


if __name__ == "__main__":
    unittest.main()

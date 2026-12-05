import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "gsi" / "compat_engine.py"
SPEC = importlib.util.spec_from_file_location("a31_compat_engine", MODULE)
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)


class CompatEngineFilesystemXmlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        engine.ROOT = self.root
        engine.report = {"stages": [], "changed": [], "warnings": []}

    def tearDown(self):
        self.temp.cleanup()

    def test_android_mount_symlinks_are_not_reported_as_dangling(self):
        (self.root / "system/bin").mkdir(parents=True)
        (self.root / "system/bin/init").write_text("init")
        (self.root / "system/system_ext/bin").mkdir(parents=True)
        (self.root / "system/system_ext/bin/wificond").write_text("wificond")
        (self.root / "init").symlink_to("/system/bin/init")
        (self.root / "system_ext").symlink_to("/system/system_ext")
        (self.root / "sdcard").symlink_to("/storage/self/primary")
        (self.root / "system/lib64").mkdir(parents=True)
        (self.root / "system/lib64/libc.so").symlink_to("/apex/com.android.runtime/lib64/bionic/libc.so")
        (self.root / "system/bin/missing").symlink_to("/system/bin/not-present")
        engine.stage8()
        details = engine.report["stages"][-1]["details"]
        self.assertEqual(5, details["symlink_count"])
        self.assertEqual(1, len(details["dangling_symlinks"]))
        self.assertEqual(2, len(details["external_mount_symlinks"]))
        self.assertEqual("needs-review", engine.report["stages"][-1]["status"])

    def test_partition_scoped_product_identity_is_not_flagged_as_missing(self):
        build = self.root / "system/build.prop"
        build.parent.mkdir(parents=True)
        build.write_text(
            "ro.build.version.sdk=37\n"
            "ro.build.version.release=17\n"
            "ro.build.version.security_patch=2026-11-05\n"
            "ro.product.system.device=m3qxxx\n"
            "ro.product.system.model=SM-S948B\n"
            "ro.system.build.fingerprint=samsung/m3qxxx/qssi_64:17/BUILD:user/release-keys\n"
        )
        engine.stage6()
        stage = engine.report["stages"][-1]
        self.assertEqual("audit", stage["status"])
        self.assertEqual([], stage["details"]["missing_global_properties"])
        self.assertIn("ro.product.device", stage["details"]["namespaced_only_properties"])
        self.assertIn("ro.build.fingerprint", stage["details"]["namespaced_only_properties"])
        self.assertIn("ro.vndk.version", stage["details"]["vendor_scope_expected_not_present_in_system_image"])

    def test_vendor_multi_root_xml_and_empty_placeholder_are_not_standard_xml_errors(self):
        (self.root / "system/etc").mkdir(parents=True)
        (self.root / "system/etc/valid.xml").write_text("<root><item/></root>")
        (self.root / "system/etc/ADP.xml").write_text("<record/><record/>")
        (self.root / "system/etc/other.xml").write_text("<a/><b/>")
        (self.root / "system/etc/PAICheck.xml").write_text("")
        (self.root / "system/etc/default-permissions").mkdir()
        (self.root / "system/etc/default-permissions/default-permissions-com.samsung.android.simagent.xml").write_text(
            "<permissions>\n<exception package=\"com.samsung.android.simagent\">\n"
        )
        engine.stage20()
        details = engine.report["stages"][-1]["details"]
        self.assertEqual(1, details["valid_count"])
        self.assertEqual(2, details["invalid_count"])
        self.assertEqual(1, details["multi_root_or_fragment_count"])
        self.assertEqual(1, details["empty_placeholder_count"])
        self.assertEqual("needs-review", engine.report["stages"][-1]["status"])


if __name__ == "__main__":
    unittest.main()

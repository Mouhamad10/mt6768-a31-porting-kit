import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "vendor_gsi_bridge.py"
sys.path.insert(0, str(SCRIPT.parent))
import patch_transaction as tx
SPEC = importlib.util.spec_from_file_location("vendor_gsi_bridge", SCRIPT)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class VendorGsiBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.vendor = self.root / "vendor"
        self.system = self.root / "system"
        (self.vendor / "etc").mkdir(parents=True)
        (self.vendor / "etc" / "media_profiles_V1_0.xml").write_text(
            '<?xml version="1.0"?><MediaSettings><CamcorderProfiles/></MediaSettings>\n'
        )
        (self.system / "build.prop").parent.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_engine(self, apply=False):
        import subprocess
        report = self.root / "report.json"
        transaction_report = self.root / "transaction.json"
        backup_dir = self.root / "backups"
        cmd = [sys.executable, str(SCRIPT), "--vendor-root", str(self.vendor),
               "--system-root", str(self.system), "--report", str(report),
               "--transaction-report", str(transaction_report),
               "--backup-dir", str(backup_dir)]
        if apply:
            cmd.append("--apply")
        proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
        return proc, report, transaction_report, backup_dir

    def test_copy_only_with_exact_gsi_reference_and_transactional_rollback(self):
        (self.system / "build.prop").write_text(
            "ro.build.version.sdk=37\nmedia.settings.xml=/vendor/etc/media_profiles_vendor.xml\n"
        )
        _, report_path, transaction_report, backup_dir = self.run_engine(apply=True)
        dst = self.vendor / "etc" / "media_profiles_vendor.xml"
        self.assertTrue(dst.is_file())
        self.assertEqual(dst.read_bytes(), (self.vendor / "etc" / "media_profiles_V1_0.xml").read_bytes())
        report = __import__("json").loads(report_path.read_text())
        self.assertEqual(report["status"], "PATCHED")
        self.assertEqual(report["mutations"][0]["operation"], "transactional_copy")
        self.assertEqual(__import__("json").loads(transaction_report.read_text())["status"], "applied")
        tx.rollback(transaction_report, self.vendor, backup_dir)
        self.assertFalse(dst.exists())

    def test_no_copy_without_exact_reference(self):
        (self.system / "build.prop").write_text("ro.build.version.sdk=37\n")
        _, _, transaction_report, backup_dir = self.run_engine(apply=True)
        self.assertFalse((self.vendor / "etc" / "media_profiles_vendor.xml").exists())
        self.assertFalse(transaction_report.exists())
        self.assertFalse(backup_dir.exists())

    def test_never_overwrites_existing_vendor_file(self):
        (self.system / "build.prop").write_text(
            "media.settings.xml=/vendor/etc/media_profiles_vendor.xml\n"
        )
        dst = self.vendor / "etc" / "media_profiles_vendor.xml"
        dst.write_text("<Existing/>\n")
        self.run_engine(apply=True)
        self.assertEqual(dst.read_text(), "<Existing/>\n")

    def test_fstab_is_report_only(self):
        fstab = self.vendor / "etc" / "fstab.mt6768"
        fstab.write_text("/dev/block/mapper/product /product ext4 ro wait,logical,first_stage_mount\n")
        self.run_engine(apply=True)
        self.assertIn("first_stage_mount", fstab.read_text())

    def test_invalid_donor_xml_blocks_copy(self):
        (self.system / "build.prop").write_text(
            "media.settings.xml=/vendor/etc/media_profiles_vendor.xml\n"
        )
        (self.vendor / "etc" / "media_profiles_V1_0.xml").write_text("<broken")
        self.run_engine(apply=True)
        self.assertFalse((self.vendor / "etc" / "media_profiles_vendor.xml").exists())


if __name__ == "__main__":
    unittest.main()

import hashlib
import importlib.util
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "tools" / "default_permissions_xml_repair.py"
SPEC = importlib.util.spec_from_file_location("default_permissions_xml_repair", MODULE)
repair = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(repair)

SIMAGENT = (
    "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n"
    "<exceptions>\n \n"
    "  <exception package=\"com.samsung.android.simagent\">\n"
    "    <permission name=\"android.permission.BLUETOOTH_SCAN\" fixed=\"false\"/>\n"
    "    <permission name=\"android.permission.BLUETOOTH_CONNECT\" fixed=\"false\"/>\n"
    "  </exception>\n\n"
    "</exceptions"
).encode()

PETSERVICE_TEXT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="true"?>\n\n'
    '-<exceptions>\n\n\n'
    '-<exception package="com.samsung.petservice">\n\n'
    '<permission fixed="false" name="android.permission.READ_MEDIA_VISUAL_USER_SELECTED"/>\n\n'
    '<permission fixed="false" name="android.permission.READ_MEDIA_IMAGES"/>\n\n'
    '<permission fixed="false" name="android.permission.READ_MEDIA_VIDEO"/>\n\n'
    '<permission fixed="false" name="android.permission.READ_EXTERNAL_STORAGE"/>\n\n'
    '</exception>\n\n</exceptions>'
)
# The exact source file uses classic-Mac CR line endings; Path.read_text normalizes
# them in the evidence report, but the SHA-256 precondition is over the raw bytes.
PETSERVICE = PETSERVICE_TEXT.replace("\n", "\r").encode()

class DefaultPermissionsRepairTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.system = self.root / "system"
        self.system.mkdir()
        self.sim = self.system / "etc/default-permissions/default-permissions-com.samsung.android.simagent.xml"
        self.pet = self.system / "etc/default-permissions/default-permissions-com.samsung.petservice.xml"
        self.sim.parent.mkdir(parents=True)
        self.sim.write_bytes(SIMAGENT)
        self.pet.write_bytes(PETSERVICE)

    def tearDown(self):
        self.temp.cleanup()

    def test_fixture_hashes_match_exact_forensic_inputs(self):
        self.assertEqual(repair.REPAIRS[self.sim.relative_to(self.root).as_posix()]["sha256"], hashlib.sha256(SIMAGENT).hexdigest())
        self.assertEqual(repair.REPAIRS[self.pet.relative_to(self.root).as_posix()]["sha256"], hashlib.sha256(PETSERVICE).hexdigest())

    def test_dry_run_does_not_mutate_files(self):
        before = (self.sim.read_bytes(), self.pet.read_bytes())
        result = repair.repair(self.root, apply=False)
        self.assertEqual("DRY_RUN_READY", result["status"])
        self.assertEqual(["WOULD_REPAIR", "WOULD_REPAIR"], [x["status"] for x in result["files"]])
        self.assertEqual(before, (self.sim.read_bytes(), self.pet.read_bytes()))
        self.assertEqual([], result["mutations"])

    def test_apply_repairs_both_files_with_backups_and_preserves_permission_nodes(self):
        backups = self.root / "backups"
        before = {self.sim.name: self.sim.read_bytes(), self.pet.name: self.pet.read_bytes()}
        result = repair.repair(self.root, apply=True, backup_dir=backups)
        self.assertEqual("REPAIRS_APPLIED", result["status"])
        self.assertEqual(2, len(result["mutations"]))
        self.assertEqual(2, len(result["files"]))
        for path in (self.sim, self.pet):
            data = path.read_bytes()
            self.assertEqual("exceptions", ET.fromstring(data).tag)
            self.assertEqual(repair.permission_nodes(before[path.name]), repair.permission_nodes(data))
            self.assertEqual(repair.exception_packages(before[path.name]), repair.exception_packages(data))
            backup = backups / path.relative_to(self.root)
            self.assertEqual(before[path.name], backup.read_bytes())
        self.assertTrue(self.sim.read_bytes().endswith(b"</exceptions>"))
        self.assertNotIn(b"\r-<exceptions>", self.pet.read_bytes())
        self.assertNotIn(b"\r-<exception ", self.pet.read_bytes())
        self.assertIn(b'standalone="yes"', self.pet.read_bytes())
        self.assertNotIn(b'standalone="true"', self.pet.read_bytes())

    def test_second_run_is_idempotent(self):
        repair.repair(self.root, apply=True, backup_dir=self.root / "backups")
        hashes = (hashlib.sha256(self.sim.read_bytes()).hexdigest(), hashlib.sha256(self.pet.read_bytes()).hexdigest())
        result = repair.repair(self.root, apply=True, backup_dir=self.root / "backups2")
        self.assertEqual("NO_CHANGES", result["status"])
        self.assertEqual(["ALREADY_VALID", "ALREADY_VALID"], [x["status"] for x in result["files"]])
        self.assertEqual(hashes, (hashlib.sha256(self.sim.read_bytes()).hexdigest(), hashlib.sha256(self.pet.read_bytes()).hexdigest()))

    def test_hash_mismatch_is_never_modified(self):
        self.pet.write_bytes(self.pet.read_bytes() + b" ")
        before = self.pet.read_bytes()
        result = repair.repair(self.root, apply=True, backup_dir=self.root / "backups")
        self.assertEqual("REVIEW_REQUIRED", result["status"])
        row = next(x for x in result["files"] if x["path"].endswith("petservice.xml"))
        self.assertEqual("HASH_MISMATCH_REVIEW_REQUIRED", row["status"])
        self.assertEqual(before, self.pet.read_bytes())
        # Preflight is all-or-nothing: the exact-hash simagent candidate is not
        # applied when the other candidate is an unknown malformed variant.
        self.assertEqual(SIMAGENT, self.sim.read_bytes())

    def test_symlink_input_is_blocked(self):
        outside = self.root / "outside.xml"
        outside.write_bytes(SIMAGENT)
        self.sim.unlink()
        self.sim.symlink_to(outside)
        result = repair.repair(self.root, apply=True, backup_dir=self.root / "backups")
        row = next(x for x in result["files"] if x["path"].endswith("simagent.xml"))
        self.assertEqual("BLOCKED", row["status"])
        self.assertEqual(SIMAGENT, outside.read_bytes())
        self.assertEqual(PETSERVICE, self.pet.read_bytes())

    def test_apply_requires_backup_directory(self):
        with self.assertRaises(ValueError):
            repair.repair(self.root, apply=True)

if __name__ == "__main__":
    unittest.main()

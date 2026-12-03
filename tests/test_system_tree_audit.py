import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/system_tree_audit.py"


class AuditTests(unittest.TestCase):
    def run_audit(self, root, tmp):
        report = pathlib.Path(tmp) / "report.json"
        text_report = pathlib.Path(tmp) / "report.txt"
        subprocess.run(
            ["python3", str(TOOL), str(root), "--report", str(report), "--props-report", str(text_report)],
            check=True,
        )
        return json.loads(report.read_text()), text_report.read_text()

    def test_exact_duplicates_and_same_name_different_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "tree"
            (root / "system/lib64").mkdir(parents=True)
            (root / "product/lib64").mkdir(parents=True)
            (root / "system/lib64/libsame.so").write_bytes(b"identical payload")
            (root / "product/lib64/libsame-copy.so").write_bytes(b"identical payload")
            (root / "system/lib64/libdifferent.so").write_bytes(b"version one")
            (root / "product/lib64/libdifferent.so").write_bytes(b"version two")
            data, report = self.run_audit(root, tmp)
            self.assertEqual(len(data["exact_duplicate_files"]), 1)
            self.assertEqual(set(data["exact_duplicate_files"][0]["files"]), {
                "system/lib64/libsame.so", "product/lib64/libsame-copy.so"
            })
            self.assertEqual(len(data["same_basename_different_content"]), 1)
            self.assertEqual(data["same_basename_different_content"][0]["basename"], "libdifferent.so")
            self.assertIn("Exact duplicate content groups: 1", report)

    def test_property_conflict_init_and_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "tree"
            (root / "system").mkdir(parents=True)
            (root / "product/overlay").mkdir(parents=True)
            (root / "system/build.prop").write_text("ro.test=one\\nro.repeat=same\\n")
            (root / "product/build.prop").write_text("ro.test=two\\nro.repeat=same\\n")
            (root / "system/init.rc").write_text(
                "import /vendor/etc/init/foo.rc\\non property:sys.boot_completed=1\\nservice testd /system/bin/testd\\n"
            )
            (root / "product/overlay/test.apk").write_text("fixture")
            data, _ = self.run_audit(root, tmp)
            self.assertIn("ro.test", data["property_conflicts"])
            self.assertIn("ro.repeat", data["repeated_property_keys"])
            self.assertEqual(data["boot_compatibility"], "NOT ASSESSED")
            self.assertEqual(data["patches_applied"], [])
            self.assertEqual(data["apk_count"], 1)
            self.assertEqual(data["init_imports"][0]["target"], "/vendor/etc/init/foo.rc")
            self.assertEqual(data["init_services"][0]["name"], "testd")

    def test_elf_metadata_when_compiler_available(self):
        compiler = shutil.which("cc") or shutil.which("gcc")
        if not compiler:
            self.skipTest("C compiler unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "tree"
            (root / "system/lib64").mkdir(parents=True)
            source = pathlib.Path(tmp) / "fixture.c"
            source.write_text("int fixture(void){return 42;}\\n")
            library = root / "system/lib64/libfixture.so"
            subprocess.run([compiler, "-shared", "-fPIC", str(source), "-Wl,-soname,libfixture.so", "-o", str(library)], check=True)
            data, _ = self.run_audit(root, tmp)
            item = next(x for x in data["elf"] if x["path"].endswith("libfixture.so"))
            self.assertTrue(item["elf_class"])
            self.assertTrue(item["machine"])
            self.assertEqual(item["soname"], "libfixture.so")

    def test_bad_elf_is_reported_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "tree"
            (root / "system/lib64").mkdir(parents=True)
            (root / "system/lib64/broken.so").write_bytes(b"\\x7fELFbroken")
            data, _ = self.run_audit(root, tmp)
            self.assertTrue(any(x["path"].endswith("broken.so") for x in data["errors"]))


if __name__ == "__main__":
    unittest.main()

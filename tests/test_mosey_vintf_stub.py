import pathlib
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]


class MoseyVintfStubTests(unittest.TestCase):
    def test_manifest_declares_exact_sdk37_required_aidl_instance(self):
        path = ROOT / "vendor/mosey/manifest_mosey.xml"
        root = ET.parse(path).getroot()
        self.assertEqual("device", root.get("type"))
        hal = root.find("./hal")
        self.assertIsNotNone(hal)
        self.assertEqual("aidl", hal.get("format"))
        self.assertEqual("com.google.android.moseyservice", hal.findtext("name"))
        self.assertEqual("IMoseyService/default", hal.findtext("fqname"))

    def test_directory_explicitly_disclaims_runtime_service(self):
        readme = (ROOT / "vendor/mosey/README.md").read_text()
        self.assertIn("declaration-only", readme)
        self.assertIn("does not include", readme)
        self.assertIn("does not make", readme)


if __name__ == "__main__":
    unittest.main()

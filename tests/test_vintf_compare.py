import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from vintf_compare import compare


class Tests(unittest.TestCase):
    def make_trees(self, td):
        target = pathlib.Path(td) / "target"
        donor = pathlib.Path(td) / "donor"
        (target / "etc/vintf").mkdir(parents=True)
        (donor / "etc/vintf").mkdir(parents=True)
        return target, donor

    def test_standard_child_element_manifest_and_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/manifest.xml").write_text(
                '<manifest><hal format="hidl"><name>android.hardware.foo</name>'
                '<transport>hwbinder</transport><version>1.0</version>'
                '<interface><name>IFoo</name><instance>default</instance></interface>'
                '</hal></manifest>'
            )
            (donor / "etc/vintf/manifest.xml").write_text(
                '<manifest><hal format="hidl"><name>android.hardware.foo</name>'
                '<transport>hwbinder</transport><version>1.1</version>'
                '<interface><name>IFoo</name><instance>default</instance></interface>'
                '</hal><hal><name>android.hardware.bar</name>'
                '<interface><name>IBar</name><instance>default</instance></interface>'
                '</hal></manifest>'
            )
            result = compare(target, donor)
            self.assertTrue(result["comparison_complete"])
            self.assertEqual(len(result["donor_only_entries"]), 1)
            self.assertEqual(result["donor_only_entries"][0]["package"], "android.hardware.bar")
            self.assertEqual(len(result["shared_entries"]), 1)
            self.assertEqual(
                result["shared_entries"][0]["metadata_difference"]["version"],
                {"target": "1.0", "donor": "1.1"},
            )

    def test_attribute_compatibility_and_fqname(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/manifest.xml").write_text(
                '<manifest><hal name="android.hardware.foo">'
                '<interface name="IFoo"><instance>default</instance></interface>'
                '</hal></manifest>'
            )
            (donor / "etc/vintf/manifest.xml").write_text(
                '<manifest><hal name="android.hardware.foo">'
                '<fqname>@1.0::IFoo/default</fqname></hal></manifest>'
            )
            result = compare(target, donor)
            self.assertTrue(result["comparison_complete"])
            self.assertEqual(len(result["shared_entries"]), 1)
            self.assertEqual(result["shared_entries"][0]["donor"]["version"], "1.0")

    def test_malformed_vintf_xml_marks_inventory_incomplete(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/bad.xml").write_text("<oops")
            (donor / "etc/vintf/manifest.xml").write_text("<manifest/>")
            result = compare(target, donor)
            self.assertFalse(result["comparison_complete"])
            self.assertEqual(len(result["parse_errors"]["target"]), 1)
            self.assertIn("bad.xml", result["parse_errors"]["target"][0]["file"])
            self.assertIn("INCOMPLETE", result["assessment"])

    def test_non_vintf_malformed_xml_is_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/ADP.xml").write_text("<not-vintf")
            (target / "etc/vintf/manifest.xml").write_text("<manifest/>")
            (donor / "etc/vintf/manifest.xml").write_text("<manifest/>")
            result = compare(target, donor)
            self.assertTrue(result["comparison_complete"])
            self.assertEqual(result["parse_errors"], {"target": [], "donor": []})

    def test_missing_tree_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            target = pathlib.Path(td) / "missing"
            donor = pathlib.Path(td) / "donor"
            donor.mkdir()
            with self.assertRaises(FileNotFoundError):
                compare(target, donor)


if __name__ == "__main__":
    unittest.main()

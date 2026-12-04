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
            (donor / "etc/vintf/manifest.xml").write_text('<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.other" version="1.0"><interface name="IOther"><instance>default</instance></interface></hal></manifest>')
            result = compare(target, donor)
            self.assertFalse(result["comparison_complete"])
            self.assertEqual(len(result["parse_errors"]["target"]), 1)
            self.assertIn("bad.xml", result["parse_errors"]["target"][0]["file"])
            self.assertIn("INCOMPLETE", result["assessment"])

    def test_non_vintf_malformed_xml_is_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/ADP.xml").write_text("<not-vintf")
            (target / "etc/vintf/manifest.xml").write_text('<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.other" version="1.0"><interface name="IOther"><instance>default</instance></interface></hal></manifest>')
            (donor / "etc/vintf/manifest.xml").write_text('<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.other" version="1.0"><interface name="IOther"><instance>default</instance></interface></hal></manifest>')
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


    def test_framework_matrix_required_hal_is_matched_with_version_range(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix version="1.0" type="framework" level="1">'
                '<hal format="hidl" optional="false"><name>android.hardware.foo</name>'
                '<version>1.0-2</version><interface><name>IFoo</name>'
                '<instance>default</instance></interface></hal></compatibility-matrix>'
            )
            (donor / "etc/vintf/manifest.xml").write_text(
                '<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.foo" version="1.1">'
                '<interface name="IFoo"><instance>default</instance></interface></hal></manifest>'
            )
            result = compare(str(target), str(donor))
            matrix = result["matrix_compatibility"]
            self.assertEqual(matrix["framework_requirement_count"], 1)
            self.assertEqual(len(matrix["framework"]["satisfied"]), 1)
            self.assertEqual(matrix["framework"]["missing_required"], [])
            self.assertNotEqual(matrix["status"], "FAIL")

    def test_missing_required_framework_matrix_hal_is_a_failure(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix type="framework" level="1"><hal format="hidl">'
                '<name>android.hardware.foo</name><version>1.0</version>'
                '<interface><name>IFoo</name><instance>default</instance></interface>'
                '</hal></compatibility-matrix>'
            )
            (donor / "etc/vintf/manifest.xml").write_text('<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.other" version="1.0"><interface name="IOther"><instance>default</instance></interface></hal></manifest>')
            result = compare(target, donor)
            matrix = result["matrix_compatibility"]
            self.assertEqual(matrix["status"], "FAIL")
            self.assertEqual(len(matrix["framework"]["missing_required"]), 1)

    def test_optional_missing_matrix_hal_is_not_a_required_failure(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix type="framework" level="1"><hal format="hidl" optional="true">'
                '<name>android.hardware.optional</name><version>1.0</version>'
                '<interface><name>IOptional</name><instance>default</instance></interface>'
                '</hal></compatibility-matrix>'
            )
            (target / "system").mkdir(parents=True, exist_ok=True)
            (target / "system/build.prop").write_text("ro.build.version.sdk=35\n")
            (donor / "etc/vintf/manifest.xml").write_text('<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.other" version="1.0"><interface name="IOther"><instance>default</instance></interface></hal></manifest>')
            result = compare(target, donor)
            matrix = result["matrix_compatibility"]
            self.assertEqual(matrix["system_sdk"], 35)
            self.assertEqual(matrix["status"], "PASS_WITH_PARTIAL_COVERAGE")
            self.assertEqual(matrix["framework"]["missing_required"], [])
            self.assertEqual(len(matrix["framework"]["missing_optional"]), 1)

    def test_android_16_plus_ignores_optional_matrix_attribute(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "system").mkdir(parents=True, exist_ok=True)
            (target / "system/build.prop").write_text("ro.build.version.sdk=37\n")
            (target / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix type="framework" level="1"><hal format="hidl" optional="true">'
                '<name>android.hardware.optional</name><version>1.0</version>'
                '<interface><name>IOptional</name><instance>default</instance></interface>'
                '</hal></compatibility-matrix>'
            )
            (donor / "etc/vintf/manifest.xml").write_text(
                '<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.other" version="1.0">'
                '<interface name="IOther"><instance>default</instance></interface></hal></manifest>'
            )
            result = compare(target, donor)
            matrix = result["matrix_compatibility"]
            self.assertEqual(matrix["optional_semantics"], "optional_attribute_ignored_android_16_plus")
            self.assertEqual(matrix["status"], "FAIL")
            self.assertEqual(len(matrix["framework"]["missing_required"]), 1)

    def test_newer_hidl_provider_version_satisfies_older_matrix_minimum(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix type="framework" level="1"><hal format="hidl">'
                '<name>android.hardware.foo</name><version>1.0-2</version>'
                '<interface><name>IFoo</name><instance>default</instance></interface>'
                '</hal></compatibility-matrix>'
            )
            (donor / "etc/vintf/manifest.xml").write_text(
                '<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.foo" version="1.3">'
                '<interface name="IFoo"><instance>default</instance></interface></hal></manifest>'
            )
            result = compare(target, donor)
            self.assertEqual(len(result["matrix_compatibility"]["framework"]["satisfied"]), 1)
            self.assertEqual(result["matrix_compatibility"]["framework"]["incompatible_versions"], [])

    def test_hidl_manifest_range_can_cover_matrix_minimum(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix type="framework" level="1"><hal format="hidl">'
                '<name>android.hardware.foo</name><version>1.1-2</version>'
                '<interface><name>IFoo</name><instance>default</instance></interface>'
                '</hal></compatibility-matrix>'
            )
            (donor / "etc/vintf/manifest.xml").write_text(
                '<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.foo" version="1.0-2">'
                '<interface name="IFoo"><instance>default</instance></interface></hal></manifest>'
            )
            result = compare(target, donor)
            self.assertEqual(len(result["matrix_compatibility"]["framework"]["satisfied"]), 1)

    def test_framework_matrix_provider_below_required_minimum_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix type="framework" level="1"><hal format="hidl">'
                '<name>android.hardware.foo</name><version>1.0-2</version>'
                '<interface><name>IFoo</name><instance>default</instance></interface>'
                '</hal></compatibility-matrix>'
            )
            (donor / "etc/vintf/manifest.xml").write_text(
                '<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.foo" version="0.9">'
                '<interface name="IFoo"><instance>default</instance></interface></hal></manifest>'
            )
            result = compare(target, donor)
            matrix = result["matrix_compatibility"]
            self.assertEqual(matrix["status"], "FAIL")
            self.assertEqual(len(matrix["framework"]["incompatible_versions"]), 1)

    def test_device_matrix_requirements_are_checked_against_system_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/manifest.xml").write_text(
                '<manifest><hal format="aidl" name="android.frameworks.foo" version="1">'
                '<interface name="IFoo"><instance>default</instance></interface></hal></manifest>'
            )
            (donor / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix type="device"><hal format="aidl">'
                '<name>android.frameworks.foo</name><version>1</version>'
                '<interface><name>IFoo</name><instance>default</instance></interface>'
                '</hal></compatibility-matrix>'
            )
            result = compare(target, donor)
            matrix = result["matrix_compatibility"]
            self.assertEqual(len(matrix["device"]["satisfied"]), 1)
            self.assertEqual(matrix["device"]["missing_required"], [])

    def test_regex_instance_matches_manifest_instance(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/compatibility_matrix.xml").write_text(
                '<compatibility-matrix type="framework" level="1"><hal format="hidl">'
                '<name>android.hardware.foo</name><version>1.0</version>'
                '<interface><name>IFoo</name><regex-instance>foo/[0-9]+</regex-instance></interface>'
                '</hal></compatibility-matrix>'
            )
            (donor / "etc/vintf/manifest.xml").write_text(
                '<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.foo" version="1.0">'
                '<interface name="IFoo"><instance>foo/0</instance></interface></hal></manifest>'
            )
            result = compare(target, donor)
            self.assertEqual(len(result["matrix_compatibility"]["framework"]["satisfied"]), 1)

    def test_matrix_parse_error_marks_matrix_assessment_incomplete(self):
        with tempfile.TemporaryDirectory() as td:
            target, donor = self.make_trees(td)
            (target / "etc/vintf/compatibility_matrix.xml").write_text("<compatibility-matrix")
            (donor / "etc/vintf/manifest.xml").write_text('<manifest type="device" target-level="1"><hal format="hidl" name="android.hardware.other" version="1.0"><interface name="IOther"><instance>default</instance></interface></hal></manifest>')
            result = compare(target, donor)
            self.assertFalse(result["comparison_complete"])
            self.assertEqual(result["matrix_compatibility"]["status"], "INCOMPLETE")


if __name__ == "__main__":
    unittest.main()

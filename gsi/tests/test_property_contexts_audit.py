import importlib.util
import pathlib
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "property_contexts_audit.py"
SPEC = importlib.util.spec_from_file_location("property_contexts_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PropertyContextsAuditTests(unittest.TestCase):
    def test_conflicting_exact_and_prefix_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            p = root / "vendor_property_contexts"
            p.write_text(
                "vendor.demo u:object_r:vendor_demo_prop:s0 exact string\n"
                "vendor.demo u:object_r:other_prop:s0 exact string\n"
                "vendor.demo. u:object_r:vendor_demo_prefix:s0\n"
                "vendor.demo.feature u:object_r:feature_prop:s0 exact string\n"
            )
            report = MODULE.audit(root)
            self.assertIn("vendor.demo", report["conflicting_exact_contexts"])
            self.assertEqual(1, len(report["explicit_prefix_exact_overlap_candidates"]))
            self.assertEqual([], report["parse_errors"])
            self.assertTrue(report["safety"]["read_only"])

    def test_duplicate_prefix_rules_across_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "system_property_contexts").write_text(
                "init.svc.vendor.wvkprov_server_hal u:object_r:system_prop:s0 prefix\n"
            )
            (root / "vendor_property_contexts").write_text(
                "init.svc.vendor.wvkprov_server_hal u:object_r:vendor_prop:s0 prefix\n"
            )
            report = MODULE.audit(root)
            rows = report["duplicate_prefix_keys"]["init.svc.vendor.wvkprov_server_hal"]
            self.assertEqual(2, len(rows))
            self.assertIn(
                "init.svc.vendor.wvkprov_server_hal",
                report["conflicting_prefix_contexts"],
            )
            self.assertEqual(
                {"system_property_contexts", "vendor_property_contexts"},
                {row["file"] for row in rows},
            )
            self.assertTrue(report["safety"]["read_only"])

    def test_cross_tree_system_vendor_prefix_collision(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            system = root / "system"
            vendor = root / "vendor"
            system.mkdir()
            vendor.mkdir()
            (system / "plat_property_contexts").write_text(
                "init.svc.vendor.wvkprov_server_hal u:object_r:system_prop:s0 prefix\\n"
            )
            (vendor / "vendor_property_contexts").write_text(
                "init.svc.vendor.wvkprov_server_hal u:object_r:vendor_prop:s0 prefix\\n"
            )
            report = MODULE.audit(system, compare_roots=[vendor])
            key = "init.svc.vendor.wvkprov_server_hal"
            rows = report["conflicting_prefix_contexts"][key]
            self.assertEqual(2, len(rows))
            self.assertEqual({"primary", "compare_1"}, {row["source"] for row in rows})
            self.assertEqual(
                {"system_prop", "vendor_prop"},
                {row["context"].split(":")[2] for row in rows},
            )
            self.assertEqual(
                {"plat_property_contexts", "vendor_property_contexts"},
                {row["file"] for row in rows},
            )
            self.assertTrue(report["safety"]["read_only"])

    def test_duplicate_identical_prefix_is_reported_but_not_conflicting(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "vendor_property_contexts").write_text(
                "init.svc.demo u:object_r:demo_prop:s0 prefix\n"
                "init.svc.demo u:object_r:demo_prop:s0 prefix\n"
            )
            report = MODULE.audit(root)
            self.assertIn("init.svc.demo", report["duplicate_prefix_keys"])
            self.assertNotIn("init.svc.demo", report["conflicting_prefix_contexts"])

    def test_aosp_default_prefix_and_exact_type_are_parsed_correctly(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "plat_property_contexts").write_text(
                "ro.vendor. u:object_r:vendor_prop:s0\n"
                "ro.vendor.build u:object_r:build_prop:s0 exact string\n"
            )
            report = MODULE.audit(root)
            rows = {row["key"]: row for row in report["rules"]}
            self.assertEqual("prefix", rows["ro.vendor."]["mode"])
            self.assertEqual("exact", rows["ro.vendor.build"]["mode"])
            self.assertEqual("u:object_r:build_prop:s0", rows["ro.vendor.build"]["context"])
            self.assertEqual(["string"], rows["ro.vendor.build"]["extra"])
            self.assertEqual(1, len(report["explicit_prefix_exact_overlap_candidates"]))
            self.assertEqual([], report["parse_errors"])

    def test_comments_and_malformed_lines(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "system_property_contexts").write_text(
                "# comment\n\nnot-enough-fields\nfoo u:object_r:foo_prop:s0 # note\n"
            )
            report = MODULE.audit(root)
            self.assertEqual(1, len(report["parse_errors"]))
            self.assertEqual(1, report["rule_count"])


if __name__ == "__main__":
    unittest.main()

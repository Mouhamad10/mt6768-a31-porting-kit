import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "tools" / "a31_targeted_compat_evidence.py"
SPEC = importlib.util.spec_from_file_location("a31_targeted_compat_evidence", MODULE)
evidence = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evidence)


class TargetedCompatEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.system = self.root / "system-root"
        self.vendor = self.root / "vendor-root"
        self.system.mkdir()
        self.vendor.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_platform_gid_is_checked_against_exact_vendor_group_file(self):
        path = self.system / "system/etc/permissions/platform.xml"
        path.parent.mkdir(parents=True)
        path.write_text('<permissions><permission name="x"><group gid="vendor_flush_group"/></permission></permissions>')
        group = self.vendor / "etc/group"
        group.parent.mkdir(parents=True)
        group.write_text("vendor_flush_group:x:1234:\n")
        result = evidence.platform_gid_evidence(self.system, self.vendor)
        item = result["vendor_gid_results"]["vendor_flush_group"]
        self.assertTrue(item["vendor_group_file_match"])
        self.assertEqual("found_in_vendor_etc_group", item["status"])

    def test_c2_default0_requires_manifest_and_service_binary_evidence(self):
        manifest = self.vendor / "etc/vintf/manifest/sec_c2_manifest_default0_1_2.xml"
        manifest.parent.mkdir(parents=True)
        manifest.write_text('<manifest><hal><name>vendor.samsung.hardware.media.c2</name><fqname>IComponentStore/default0</fqname></hal></manifest>')
        rc = self.vendor / "etc/init/samsung.software.media.c2@1.0-service.rc"
        rc.parent.mkdir(parents=True)
        rc.write_text("service vendor.c2 /vendor/bin/hw/samsung.software.media.c2@1.0-service\n")
        binary = self.vendor / "bin/hw/samsung.software.media.c2@1.0-service"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"\x7fELF\x00IComponentStore/default0")
        result = evidence.c2_default0_evidence(self.vendor)
        self.assertTrue(result["manifest_files"][0]["declares_default0"])
        self.assertIn("service vendor.c2", result["init_rc_files"][0]["text"])
        self.assertTrue(result["candidate_service_binaries"][0]["contains_default0_string"])

    def test_malformed_default_permissions_xml_is_captured_with_hash_and_raw_text(self):
        path = self.system / "system/etc/default-permissions/default-permissions-com.example.xml"
        path.parent.mkdir(parents=True)
        raw = "<permissions>\\n<exception package=\"com.example\">\\n"
        path.write_text(raw)
        result = evidence.malformed_default_permissions_evidence(self.system)
        self.assertEqual(1, result["malformed_file_count"])
        self.assertEqual(raw, result["files"][0]["raw_text"])
        self.assertEqual(evidence.sha256(path), result["files"][0]["sha256"])

    def test_missing_vendor_users_and_groups_are_matched_to_donor_verified_ids(self):
        rc = self.system / "system/etc/init/vendor-services.rc"
        rc.parent.mkdir(parents=True)
        rc.write_text(
            "service vendor.dsms /vendor/bin/dsms\n"
            "    user vendor_dsms\n"
            "    group vendor_dsms\n"
            "service vendor.knox /vendor/bin/knox\n"
            "    user vendor_knoxcore\n"
            "    group vendor_knoxcore\n"
        )
        etc = self.vendor / "etc"
        etc.mkdir(parents=True)
        (etc / "passwd").write_text("root:x:0:0::/:/bin/sh\n")
        (etc / "group").write_text("root:x:0:\n")
        result = evidence.vendor_account_reference_evidence(self.system, self.vendor)
        self.assertEqual(["vendor_dsms", "vendor_knoxcore"], result["missing_vendor_users"])
        self.assertEqual(["vendor_dsms", "vendor_knoxcore"], result["missing_vendor_groups"])
        self.assertEqual(5031, result["known_samsung_id_candidates"]["vendor_dsms"]["uid"])
        self.assertEqual(5250, result["known_samsung_id_candidates"]["vendor_knoxcore"]["gid"])

    def test_mosey_vintf_declaration_is_not_misreported_as_runtime_service(self):
        manifest = self.vendor / "etc/vintf/manifest/manifest_mosey.xml"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(
            '<manifest version="9.0" type="device"><hal format="aidl">'
            '<name>com.google.android.moseyservice</name>'
            '<fqname>IMoseyService/default</fqname>'
            '</hal></manifest>'
        )
        result = evidence.mosey_hal_evidence(self.vendor)
        self.assertEqual("VINTF_DECLARED_RUNTIME_SERVICE_MISSING", result["status"])
        self.assertTrue(result["manifest"]["matches_required_android_aidl_instance"])
        self.assertFalse(result["runtime_files"]["mosey_server"]["present"])
        self.assertIn("no runtime Binder service", result["decision"])

    def test_bpf_loader_and_objects_are_reported_without_claiming_kernel_support(self):
        bpf_dir = self.system / "system/etc/bpf"
        bpf_dir.mkdir(parents=True)
        (bpf_dir / "sample.bpf").write_bytes(b"not-an-elf-object")
        loader = self.system / "system/bin/bpfloader"
        loader.parent.mkdir(parents=True)
        loader.write_bytes(b"loader")
        result = evidence.bpf_evidence(self.system)
        self.assertEqual(1, result["object_count"])
        self.assertTrue(result["loaders"]["bpfloader"]["present"])
        self.assertEqual("object format and loader presence only; no verifier/runtime claim", result["decision"])

    def test_epoll_syscall_report_distinguishes_a31_candidate_from_stock_source(self):
        result = evidence.epoll_import_evidence(self.system, self.vendor)
        self.assertIn("4.14.357", result["target_kernel_baseline"])
        self.assertEqual("4.14.186", result["stock_kernel_source_baseline"])
        self.assertEqual("operator_supplied_unverified_openwrt_only", result["target_kernel_evidence"])

    def test_compressed_apex_archive_members_are_recorded_read_only(self):
        apex_dir = self.system / "system/apex"
        apex_dir.mkdir(parents=True)
        apex = apex_dir / "com.google.android.permission_compressed.apex"
        with zipfile.ZipFile(apex, "w") as archive:
            archive.writestr("apex_manifest.pb", b"manifest")
            archive.writestr("apex_payload.img", b"payload")
            archive.writestr("apex_pubkey", b"pubkey")
        result = evidence.compressed_apex_evidence(self.system)
        self.assertEqual(1, result["count"])
        item = result["packages"][0]
        self.assertTrue(item["has_manifest_pb"])
        self.assertTrue(item["has_payload_img"])
        self.assertTrue(item["has_pubkey"])

    def test_assessment_rejects_symlink_roots(self):
        link = self.root / "system-link"
        link.symlink_to(self.system, target_is_directory=True)
        with self.assertRaises(ValueError):
            evidence.assess(link, self.vendor)


if __name__ == "__main__":
    unittest.main()

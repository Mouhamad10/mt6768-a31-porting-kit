import json, subprocess, sys, tempfile, unittest
from pathlib import Path

class PairAssessmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.base=Path(self.tmp.name)
        self.vendor=self.base/"vendor"
        self.system=self.base/"system"
        (self.vendor/"etc/selinux").mkdir(parents=True)
        (self.system/"system/etc/selinux/mapping").mkdir(parents=True)
        (self.vendor/"build.prop").write_text(
            "ro.vendor.build.fingerprint=samsung/a31nsxx/a31:12/SP1A/A315G:user/release-keys\n"
            "ro.vndk.version=31\n")
        (self.system/"system/build.prop").write_text("ro.build.version.sdk=37\n")
        (self.vendor/"etc/selinux/plat_sepolicy_vers.txt").write_text("31.0\n")
        (self.system/"system/etc/selinux/mapping/31.0.cil").write_text("(type a31_test)\n")
        self.report=self.base/"pair-report.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_cli_reports_variant_sdk_gap_and_mapping(self):
        script=Path(__file__).resolve().parents[1]/"tools/a31_pair_assessment.py"
        result=subprocess.run([sys.executable,str(script),
            "--vendor-root",str(self.vendor),"--system-root",str(self.system),
            "--target-model","SM-A315F","--kernel","4.14.186","--kernel-bpf-backport","5.4","--kernel-test-status","not_tested",
            "--reference-kernel","4.14.357","--reference-kernel-bpf-backport","5.15","--reference-kernel-test-status","openwrt_only",
            "--report",str(self.report)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(self.report.read_text())
        self.assertTrue(report["variant_mismatch"])
        self.assertEqual(report["system_sdk_vs_vendor_vndk"]["gap"],6)
        self.assertTrue(report["selinux"]["mapping_present"])
        self.assertFalse(report["apex"]["vendor_vndk_apex_present"])
        vndk_review=next(x for x in report["review_candidates"] if x["id"]=="system_sdk_vs_vendor_vndk_gap")
        self.assertEqual(vndk_review["severity"],"high")
        ids={x["id"] for x in report["review_candidates"]}
        self.assertIn("vendor_variant_mismatch",ids)
        self.assertIn("android17_kernel_bpf_compatibility",ids)
        self.assertIn("kernel_bpf_backport_unverified",ids)
        self.assertEqual(report["target"]["kernel"],"4.14.186")
        self.assertEqual(report["target"]["reported_bpf_backport"],"5.4")
        self.assertEqual(report["target"]["kernel_test_status"],"not_tested")
        self.assertEqual(report["kernel_reference"]["kernel"],"4.14.357")
        self.assertEqual(report["kernel_reference"]["reported_bpf_backport"],"5.15")
        self.assertEqual(report["kernel_reference"]["test_status"],"openwrt_only")
        self.assertIn("openwrt_kernel_reference_not_android_proof",{x["id"] for x in report["review_candidates"]})
        self.assertEqual(report["automatic_mutations"],[])
        self.assertEqual(report["boot_compatibility"],"NOT_ASSESSED")

    def test_matching_vndk_apex_presence_refines_sdk_vndk_review(self):
        apex = self.system / "system/apex"
        apex.mkdir(parents=True)
        (apex / "com.android.vndk.v31.apex").write_bytes(b"test apex placeholder")
        (apex / "com.android.vndk.v32.apex").write_bytes(b"test apex placeholder")
        script=Path(__file__).resolve().parents[1]/"tools/a31_pair_assessment.py"
        result=subprocess.run([sys.executable,str(script),
            "--vendor-root",str(self.vendor),"--system-root",str(self.system),
            "--target-model","SM-A315F","--kernel","4.14.186",
            "--report",str(self.report)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["apex"]["vendor_vndk_apex_name"],"com.android.vndk.v31.apex")
        self.assertTrue(report["apex"]["vendor_vndk_apex_present"])
        self.assertTrue(report["apex"]["vndk_v32_apex_present"])
        self.assertEqual(report["apex"]["vndk_apex_versions_present"],[31,32])
        self.assertIn("not_required_for_vendor_vndk_31",report["apex"]["vndk_v32_role"])
        candidate=next(x for x in report["review_candidates"] if x["id"]=="system_sdk_vs_vendor_vndk_gap")
        self.assertEqual(candidate["severity"],"medium")
        self.assertTrue(candidate["evidence"]["vndk_apex_present"])
        self.assertIn("matching Vendor VNDK APEX is present",candidate["action"])

    def test_does_not_claim_mapping_missing_when_vendor_version_unknown(self):
        (self.vendor/"etc/selinux/plat_sepolicy_vers.txt").unlink()
        script=Path(__file__).resolve().parents[1]/"tools/a31_pair_assessment.py"
        subprocess.run([sys.executable,str(script),"--vendor-root",str(self.vendor),
            "--system-root",str(self.system),"--report",str(self.report)],check=True)
        report=json.loads(self.report.read_text())
        self.assertIsNone(report["selinux"]["required_mapping"])
        self.assertIsNone(report["selinux"]["mapping_present"])

if __name__=="__main__":
    unittest.main()

import json, os, subprocess, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import sepolicy_compile_audit as audit

class SepolicyCompileAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.system=self.root/"system"
        self.vendor=self.root/"vendor"
        for p in [
            self.system/"system/etc/vintf",
            self.system/"system/etc/selinux/mapping",
            self.system/"system/system_ext/etc/selinux",
            self.system/"system/product/etc/selinux",
            self.vendor/"etc/selinux",
        ]: p.mkdir(parents=True,exist_ok=True)
        (self.system/"system/etc/vintf/compatibility_matrix.device.xml").write_text(
            "<compatibility-matrix><sepolicy><kernel-sepolicy-version>31</kernel-sepolicy-version></sepolicy></compatibility-matrix>")
        (self.vendor/"etc/selinux/plat_sepolicy_vers.txt").write_text("31.0\n")
        for p in [
            self.system/"system/etc/selinux/plat_sepolicy.cil",
            self.system/"system/etc/selinux/mapping/31.0.cil",
            self.vendor/"etc/selinux/vendor_sepolicy.cil",
            self.vendor/"etc/selinux/plat_pub_versioned.cil",
            self.system/"system/system_ext/etc/selinux/system_ext_sepolicy.cil",
            self.system/"system/product/etc/selinux/product_sepolicy.cil",
        ]: p.write_text("(; fixture )\n")
        self.report=self.root/"report.json"

    def tearDown(self): self.tmp.cleanup()

    def test_build_inputs_matches_aosp_split_policy_file_set(self):
        kernel,vendor,fcm,files,assumed,scanned=audit.build_inputs(self.system,self.vendor)
        self.assertEqual(kernel,"31")
        self.assertFalse(assumed)
        self.assertEqual(vendor,"31.0")
        self.assertEqual(fcm,self.system/"system/etc/vintf/compatibility_matrix.device.xml")
        self.assertIn(self.system/"system/system_ext/etc/selinux/system_ext_sepolicy.cil",files)
        self.assertIn(self.system/"system/product/etc/selinux/product_sepolicy.cil",files)

    def test_fallback_kernel_version_is_explicitly_assumed(self):
        (self.system/"system/etc/vintf/compatibility_matrix.device.xml").write_text("<compatibility-matrix/>")
        kernel,vendor,fcm,files,assumed,scanned=audit.build_inputs(self.system,self.vendor,31)
        self.assertEqual(kernel,"31")
        self.assertIsNone(fcm)
        self.assertTrue(assumed)
        self.assertTrue(scanned)

    def test_missing_required_vendor_policy_is_incomplete(self):
        (self.vendor/"etc/selinux/plat_pub_versioned.cil").unlink()
        with self.assertRaises(FileNotFoundError):
            audit.build_inputs(self.system,self.vendor)

    def test_fake_secilc_pass_produces_policy_report(self):
        fake=self.root/"fake-secilc"
        fake.write_text("#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo fake-secilc; exit 0; fi\nwhile [ \"$#\" -gt 0 ]; do\n  if [ \"$1\" = \"-o\" ]; then shift; printf 'policy-binary' > \"$1\"; exit 0; fi\n  shift\ndone\necho 'missing -o output argument' >&2\nexit 9\n")
        fake.chmod(0o755)
        cmd=[sys.executable,str(Path(audit.__file__)),"--system-root",str(self.system),
             "--vendor-root",str(self.vendor),"--report",str(self.report),"--secilc",str(fake)]
        result=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        self.assertEqual(json.loads(self.report.read_text())["status"],"PASS")

    def test_explicit_kernel_max_is_used_when_matrix_version_is_absent(self):
        (self.system/"system/etc/vintf/compatibility_matrix.device.xml").unlink()
        fake=self.root/"fake-secilc-fallback"
        fake.write_text("#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo fake-secilc; exit 0; fi\nwhile [ \"$#\" -gt 0 ]; do if [ \"$1\" = \"-o\" ]; then shift; printf 'policy-binary' > \"$1\"; exit 0; fi; shift; done\nexit 9\n")
        fake.chmod(0o755)
        cmd=[sys.executable,str(Path(audit.__file__)),"--system-root",str(self.system),
             "--vendor-root",str(self.vendor),"--report",str(self.report),"--secilc",str(fake),
             "--kernel-policy-max","31"]
        result=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"PASS")
        self.assertEqual(report["kernel_sepolicy_version"],"31")
        self.assertIsNone(report["matrix_kernel_sepolicy_version"])

    def test_matrix_requirement_above_target_kernel_max_is_blocked(self):
        fake=self.root/"fake-secilc-never-run"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
        cmd=[sys.executable,str(Path(audit.__file__)),"--system-root",str(self.system),
             "--vendor-root",str(self.vendor),"--report",str(self.report),"--secilc",str(fake),
             "--kernel-policy-max","31"]
        # The fixture matrix declares 33; A31's verified maximum is 31.
        result=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(result.returncode,2,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"INCOMPATIBLE_MATRIX_REQUIREMENT")

    def test_policy_version_above_target_kernel_max_is_blocked(self):
        (self.system/"system/etc/vintf/compatibility_matrix.device.xml").write_text(
            "<compatibility-matrix><sepolicy><kernel-sepolicy-version>33</kernel-sepolicy-version></sepolicy></compatibility-matrix>")
        fake=self.root/"fake-secilc-max"
        fake.write_text("#!/bin/sh\\nwhile [ \\"$1\\" != \\"\\" ]; do if [ \\"$1\\" = \\"-o\\" ]; then shift; printf policy > \\"$1\\"; fi; shift; done\\nexit 0\\n")
        fake.chmod(0o755)
        cmd=[sys.executable,str(Path(audit.__file__)),"--system-root",str(self.system),
             "--vendor-root",str(self.vendor),"--report",str(self.report),"--secilc",str(fake),
             "--target-kernel-policy-max","31"]
        result=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(result.returncode,2)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"TARGET_KERNEL_INCOMPATIBLE")

    def test_fake_secilc_failure_is_reported(self):
        fake=self.root/"fake-secilc-fail"
        fake.write_text("#!/bin/sh\necho 'duplicate declaration' >&2\nexit 1\n")
        fake.chmod(0o755)
        cmd=[sys.executable,str(Path(audit.__file__)),"--system-root",str(self.system),
             "--vendor-root",str(self.vendor),"--report",str(self.report),"--secilc",str(fake)]
        result=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(result.returncode,2)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"FAIL")
        self.assertIn("duplicate declaration",report["stderr"])

if __name__=="__main__": unittest.main()

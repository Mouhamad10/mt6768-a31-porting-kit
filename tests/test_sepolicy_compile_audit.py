import json
import subprocess
import tempfile
import unittest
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
        ]:
            p.mkdir(parents=True,exist_ok=True)
        self.write_matrix(31)
        (self.vendor/"etc/selinux/plat_sepolicy_vers.txt").write_text("31.0\n")
        for p in [
            self.system/"system/etc/selinux/plat_sepolicy.cil",
            self.system/"system/etc/selinux/mapping/31.0.cil",
            self.vendor/"etc/selinux/vendor_sepolicy.cil",
            self.vendor/"etc/selinux/plat_pub_versioned.cil",
            self.system/"system/system_ext/etc/selinux/system_ext_sepolicy.cil",
            self.system/"system/product/etc/selinux/product_sepolicy.cil",
        ]:
            p.write_text("(; fixture )\n")
        self.report=self.root/"report.json"

    def write_matrix(self,version=None):
        sepolicy=(f"<sepolicy><kernel-sepolicy-version>{version}</kernel-sepolicy-version></sepolicy>" if version else "")
        (self.system/"system/etc/vintf/compatibility_matrix.device.xml").write_text(
            f"<compatibility-matrix>{sepolicy}</compatibility-matrix>")

    def fake_secilc(self, name="fake-secilc", fail=False):
        fake=self.root/name
        if fail:
            body="#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo fake-secilc; exit 0; fi\necho 'duplicate declaration' >&2\nexit 1\n"
        else:
            body="#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo fake-secilc; exit 0; fi\nwhile [ \"$#\" -gt 0 ]; do if [ \"$1\" = \"-o\" ]; then shift; printf 'policy-binary' > \"$1\"; exit 0; fi; shift; done\nexit 9\n"
        fake.write_text(body)
        fake.chmod(0o755)
        return fake

    def run_cli(self,fake,*extra):
        cmd=[sys.executable,str(Path(audit.__file__)),"--system-root",str(self.system),
             "--vendor-root",str(self.vendor),"--report",str(self.report),"--secilc",str(fake),*extra]
        return subprocess.run(cmd,capture_output=True,text=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_inputs_matches_aosp_split_policy_file_set(self):
        kernel,vendor,fcm,files,assumed,scanned=audit.build_inputs(self.system,self.vendor)
        self.assertEqual(kernel,"31")
        self.assertFalse(assumed)
        self.assertEqual(vendor,"31.0")
        self.assertEqual(fcm,self.system/"system/etc/vintf/compatibility_matrix.device.xml")
        self.assertIn(self.system/"system/system_ext/etc/selinux/system_ext_sepolicy.cil",files)
        self.assertIn(self.system/"system/product/etc/selinux/product_sepolicy.cil",files)

    def test_fallback_kernel_version_is_explicitly_assumed(self):
        self.write_matrix(None)
        kernel,vendor,fcm,files,assumed,scanned=audit.build_inputs(self.system,self.vendor,31)
        self.assertEqual(kernel,"31")
        self.assertIsNone(fcm)
        self.assertTrue(assumed)
        self.assertTrue(scanned)
        fake=self.fake_secilc()
        result=self.run_cli(fake,"--fallback-kernel-policy-version","31","--target-kernel-policy-max","31")
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"PASS_ASSUMED_POLICY_VERSION")
        self.assertTrue(report["kernel_version_assumed"])

    def test_missing_required_vendor_policy_is_incomplete(self):
        (self.vendor/"etc/selinux/plat_pub_versioned.cil").unlink()
        with self.assertRaises(FileNotFoundError):
            audit.build_inputs(self.system,self.vendor)

    def test_fake_secilc_pass_produces_policy_report(self):
        fake=self.fake_secilc()
        result=self.run_cli(fake,"--target-kernel-policy-max","31")
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"PASS")
        self.assertGreater(report["output_policy_size"],0)
        self.assertNotIn("Usage:", report["host_secilc_version"])
        self.assertIn(report["host_secilc_version_source"], ("--version", "dpkg-query:secilc", "dpkg-query failed", "--version unsupported"))

    def test_policy_version_above_target_kernel_max_is_blocked(self):
        self.write_matrix(33)
        fake=self.fake_secilc()
        result=self.run_cli(fake,"--target-kernel-policy-max","31")
        self.assertEqual(result.returncode,2,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"TARGET_KERNEL_INCOMPATIBLE")
        self.assertFalse(report["target_kernel_policy_compatible"])

    def test_scan_cil_features_detects_nlmsg_permissionx(self):
        path=self.system/"system/etc/selinux/plat_sepolicy.cil"
        path.write_text("\n(permissionx route_messages (nlmsg netlink_route_socket (0x12)))\n(allowx domain_a domain_b socket_class route_messages)\n")
        _,_,_,files,_,_=audit.build_inputs(self.system,self.vendor)
        features=audit.scan_cil_features(files)
        self.assertTrue(features["nlmsg_xperm"])
        self.assertFalse(features["netlink_xperm_policycap"])
        self.assertGreater(features["nlmsg_token_count"],0)
        self.assertEqual(features["active_nlmsg_xperm_rule_count"],1)
        evidence=next(item for item in features["evidence"] if item.get("permissionx")=="route_messages")
        self.assertEqual(evidence["line"],2)

    def test_inline_nlmsg_allowx_rule_is_detected(self):
        path=self.system/"system/etc/selinux/plat_sepolicy.cil"
        path.write_text("(allowx domain_a domain_b socket_class (nlmsg netlink_route_socket (0x12)))\\n")
        _,_,_,files,_,_=audit.build_inputs(self.system,self.vendor)
        features=audit.scan_cil_features(files)
        self.assertEqual(features["active_nlmsg_xperm_rule_count"],1)
        self.assertTrue(any(x["feature"]=="inline_nlmsg_xperm_rule" for x in features["evidence"]))

    def test_permissionx_declaration_and_allowx_reference_can_be_split_across_cil_files(self):
        plat=self.system/"system/etc/selinux/plat_sepolicy.cil"
        vendor=self.vendor/"etc/selinux/vendor_sepolicy.cil"
        plat.write_text("(permissionx route_messages (nlmsg netlink_route_socket (0x12)))\n")
        vendor.write_text("(allowx domain_a domain_b socket_class route_messages)\n")
        _,_,_,files,_,_=audit.build_inputs(self.system,self.vendor)
        features=audit.scan_cil_features(files)
        self.assertEqual(features["active_nlmsg_xperm_rule_count"],1)
        self.assertTrue(any(item["path"]==str(vendor) and item["feature"]=="xperm_rule"
                            for item in features["evidence"]))

    def test_ioctl_xperm_is_not_misclassified_as_nlmsg(self):
        path=self.system/"system/etc/selinux/plat_sepolicy.cil"
        path.write_text("(permissionx ioctl_commands (ioctl (0x5401)))\n"
                        "(allowx domain_a domain_b file ioctl_commands)\n")
        _,_,_,files,_,_=audit.build_inputs(self.system,self.vendor)
        features=audit.scan_cil_features(files)
        self.assertTrue(features["ioctl_xperm"])
        self.assertEqual(features["active_nlmsg_xperm_rule_count"],0)

    def test_netlink_xperm_policycap_alone_is_nonblocking_without_active_rules(self):
        path=self.system/"system/etc/selinux/plat_sepolicy.cil"
        path.write_text("(policycap netlink_xperm)\\n")
        fake=self.fake_secilc()
        result=self.run_cli(fake,"--target-kernel-policy-max","31",
                            "--target-kernel-nlmsg-xperm","unsupported")
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"PASS")
        self.assertTrue(report["target_kernel_feature_compatible"])
        self.assertEqual(report["cil_features"]["active_nlmsg_xperm_rule_count"],0)
        self.assertEqual(report["cil_features"]["unclassified_xperm_rule_count"],0)

    def test_unused_nlmsg_permissionx_declaration_is_nonblocking(self):
        path=self.system/"system/etc/selinux/plat_sepolicy.cil"
        path.write_text("(permissionx route_messages (nlmsg netlink_route_socket (0x12)))\\n")
        fake=self.fake_secilc()
        result=self.run_cli(fake,"--target-kernel-policy-max","31",
                            "--target-kernel-nlmsg-xperm","unsupported")
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"PASS")
        self.assertTrue(report["target_kernel_feature_compatible"])
        self.assertEqual(report["cil_features"]["active_nlmsg_xperm_rule_count"],0)

    def test_unclassified_allowx_permission_reference_remains_unverified(self):
        path=self.system/"system/etc/selinux/plat_sepolicy.cil"
        path.write_text("(allowx domain_a domain_b socket_class unknown_permission)\\n")
        fake=self.fake_secilc()
        result=self.run_cli(fake,"--target-kernel-policy-max","31",
                            "--target-kernel-nlmsg-xperm","unsupported")
        self.assertEqual(result.returncode,2,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"TARGET_KERNEL_FEATURE_UNVERIFIED")
        self.assertIsNone(report["target_kernel_feature_compatible"])
        self.assertEqual(report["cil_features"]["unclassified_xperm_rule_count"],1)
        self.assertIn("unclassified_xperm_rule",report["unsupported_policy_features"])

    def test_nlmsg_xperm_is_blocked_for_kernel_without_netlink_xperm(self):
        path=self.system/"system/etc/selinux/plat_sepolicy.cil"
        path.write_text("\n(permissionx route_messages (nlmsg netlink_route_socket (0x12)))\n(allowx domain_a domain_b socket_class route_messages)\n")
        fake=self.fake_secilc()
        result=self.run_cli(fake,"--target-kernel-policy-max","31",
                            "--target-kernel-nlmsg-xperm","unsupported")
        self.assertEqual(result.returncode,2,result.stderr+result.stdout)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"TARGET_KERNEL_FEATURE_INCOMPATIBLE")
        self.assertFalse(report["target_kernel_feature_compatible"])
        self.assertIn("active_nlmsg_xperm_rule",report["unsupported_policy_features"])

    def test_fake_secilc_failure_is_reported(self):
        fake=self.fake_secilc(fail=True)
        result=self.run_cli(fake,"--target-kernel-policy-max","31")
        self.assertEqual(result.returncode,2)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"FAIL")
        self.assertIn("duplicate declaration",report["stderr"])


if __name__=="__main__":
    unittest.main()

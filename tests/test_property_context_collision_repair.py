import json, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT=Path(__file__).resolve().parents[1]/"tools/property_context_collision_repair.py"

class PropertyContextRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.base=Path(self.tmp.name)
        self.system=self.base/"system"
        self.vendor=self.base/"vendor"
        (self.system/"system/system_ext/etc/selinux").mkdir(parents=True)
        (self.system/"system/system_ext/etc/selinux/system_ext_property_contexts").write_text(
            "init.svc.vendor.wvkprov_server_hal u:object_r:wvkprov_prop:s0 prefix\n"
            "init.svc.other u:object_r:other_prop:s0 prefix\n")
        (self.system/"system/system_ext/etc/selinux/system_ext_sepolicy.cil").write_text("(type wvkprov_prop)\n")
        (self.vendor/"etc/selinux").mkdir(parents=True)
        (self.vendor/"etc/selinux/vendor_property_contexts").write_text(
            "init.svc.vendor.wvkprov_server_hal u:object_r:vendor_wvkprov_prop:s0 prefix\n")
        (self.vendor/"etc/selinux/vendor_sepolicy.cil").write_text("(type vendor_wvkprov_prop)\n(allow bsd_31_0 vendor_wvkprov_prop (file (read getattr map open)))\n")
        (self.vendor/"etc/init").mkdir(parents=True)
        (self.vendor/"etc/init/vendor.samsung.hardware.security.widevine.keyprov@1.0-service.rc").write_text(
            "service vendor.wvkprov_server_hal /vendor/bin/vendor.samsung.hardware.security.widevine.keyprov@1.0-service\n")
        (self.vendor/"bin").mkdir(parents=True)
        (self.vendor/"bin/vendor.samsung.hardware.security.widevine.keyprov@1.0-service").write_bytes(b"service-binary")
        self.report=self.base/"repair.json"
        self.txn=self.base/"transaction.json"
        self.backups=self.base/"backups"

    def tearDown(self): self.tmp.cleanup()

    def run_repair(self,apply=False):
        cmd=[sys.executable,str(SCRIPT),"--system-root",str(self.system),"--vendor-root",str(self.vendor),
             "--report",str(self.report),"--transaction-report",str(self.txn),"--backup-dir",str(self.backups)]
        if apply: cmd.append("--apply")
        return subprocess.run(cmd,capture_output=True,text=True)

    def test_exact_collision_is_repaired_and_vendor_definition_kept(self):
        before=(self.system/"system/system_ext/etc/selinux/system_ext_property_contexts").read_text()
        result=self.run_repair(apply=True)
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"PATCHED")
        after=(self.system/"system/system_ext/etc/selinux/system_ext_property_contexts").read_text()
        self.assertNotIn("init.svc.vendor.wvkprov_server_hal",after)
        self.assertIn("init.svc.other",after)
        vendor=(self.vendor/"etc/selinux/vendor_property_contexts").read_text()
        self.assertIn("vendor_wvkprov_prop",vendor)
        self.assertTrue((self.backups/"0000-system_ext_property_contexts.bak").is_file())
        self.assertIn("init.svc.vendor.wvkprov_server_hal",before)

    def test_dry_run_does_not_mutate(self):
        target=self.system/"system/system_ext/etc/selinux/system_ext_property_contexts"
        before=target.read_bytes()
        result=self.run_repair(apply=False)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(self.report.read_text())["status"],"ELIGIBLE_DRY_RUN")
        self.assertEqual(target.read_bytes(),before)
        self.assertFalse(self.backups.exists())

    def test_blocks_when_vendor_type_is_missing(self):
        (self.vendor/"etc/selinux/vendor_sepolicy.cil").write_text("(type another_type)\n")
        result=self.run_repair(apply=True)
        self.assertEqual(result.returncode,2)
        self.assertEqual(json.loads(self.report.read_text())["status"],"BLOCKED")
        self.assertIn("not declared",json.loads(self.report.read_text())["reason"])
        self.assertIn("wvkprov_prop",(self.system/"system/system_ext/etc/selinux/system_ext_property_contexts").read_text())

    def test_blocks_when_vendor_read_allow_is_missing(self):
        (self.vendor/"etc/selinux/vendor_sepolicy.cil").write_text("(type vendor_wvkprov_prop)\\n")
        result=self.run_repair(apply=True)
        self.assertEqual(result.returncode,2)
        report=json.loads(self.report.read_text())
        self.assertIn("no bsd_31_0 read allow rule",report["reason"])
        self.assertIn("init.svc.vendor.wvkprov_server_hal",
                      (self.system/"system/system_ext/etc/selinux/system_ext_property_contexts").read_text())

    def test_missing_service_binary_does_not_block_context_repair(self):
        (self.vendor/"bin/vendor.samsung.hardware.security.widevine.keyprov@1.0-service").unlink()
        result=self.run_repair(apply=True)
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(self.report.read_text())
        self.assertEqual(report["status"],"PATCHED")
        self.assertTrue(report["vendor_service_evidence"]["service_binary_missing"])

    def test_no_conflict_is_noop(self):
        (self.system/"system/system_ext/etc/selinux/system_ext_property_contexts").write_text("init.svc.other u:object_r:other_prop:s0 prefix\n")
        result=self.run_repair(apply=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(self.report.read_text())["status"],"NO_CONFLICT")

if __name__=="__main__": unittest.main()

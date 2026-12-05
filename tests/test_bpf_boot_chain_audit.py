import importlib.util, pathlib, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location("bpf_boot_chain_audit",ROOT/"tools/bpf_boot_chain_audit.py")
MOD=importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(MOD)

class BpfBootChainAuditTests(unittest.TestCase):
    def test_detects_disabled_loader_and_netd_property_wait(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            init=root/"system/etc/init"; init.mkdir(parents=True)
            (init/"netbpfload.rc").write_text(
                "on load-bpf-programs\n    exec_start bpfloader\n"
                "service bpfloader /system/bin/false\n    class core\n    oneshot\n")
            (init/"netd.rc").write_text(
                "service netd /system/bin/netd\n    class main\n"
                "    wait_for_prop bpf.progs_loaded 1\n")
            result=MOD.audit(root)
            self.assertEqual(result["interpretation"]["loader_state"],"DISABLED_OR_STUBBED")
            self.assertTrue(result["interpretation"]["property_wait_without_setter"])
            self.assertEqual(result["bpf_services"][0]["command"],"/system/bin/false")
            self.assertEqual(len(result["bpf_property_waits"]),1)

    def test_scans_extracted_tethering_apex_init_and_binary(self):
        with tempfile.TemporaryDirectory() as td:
            base=pathlib.Path(td)
            root=base/"sysroot"; sysinit=root/"system/etc/init"; sysinit.mkdir(parents=True)
            apex_root=base/"apex-work"
            apex=apex_root/"com.android.tethering/root"
            init=apex/"etc/init"; init.mkdir(parents=True)
            bindir=apex/"bin"; bindir.mkdir(parents=True)
            binary=bindir/"netbpfload"; binary.write_bytes(b"test-binary")
            (init/"netbpfload.rc").write_text(
                "service mdnsd_netbpfload /apex/com.android.tethering/bin/netbpfload\\n"
                "    class core\\n    oneshot\\n"
                "on boot\\n    wait_for_prop bpf.progs_loaded 1\\n")
            result=MOD.audit(root,apex_root)
            self.assertEqual(result["apex_init_rc_count"],1)
            service=result["bpf_services"][0]
            self.assertEqual(service["name"],"mdnsd_netbpfload")
            self.assertTrue(service["binary"]["exists"])
            self.assertEqual(service["binary"]["sha256"],MOD.sha256(binary))
            self.assertEqual(len(result["bpf_property_waits"]),1)
            self.assertTrue(result["bpf_property_waits"][0]["file"].startswith("apex-extracted/"))

    def test_does_not_invent_a_loader_or_property_wait(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); init=root/"system/etc/init"; init.mkdir(parents=True)
            (init/"netd.rc").write_text("service netd /system/bin/netd\n    class main\n")
            result=MOD.audit(root)
            self.assertEqual(result["interpretation"]["loader_state"],"NO_SYSTEM_INIT_SERVICE_FOUND")
            self.assertFalse(result["interpretation"]["property_wait_without_setter"])

if __name__=="__main__": unittest.main()

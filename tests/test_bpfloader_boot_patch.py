import importlib.util, pathlib, unittest
P=pathlib.Path(__file__).resolve().parents[1]/"tools/bpfloader_boot_patch.py"
S=importlib.util.spec_from_file_location("bpfboot",P); M=importlib.util.module_from_spec(S); S.loader.exec_module(M)
class BpfloaderBootPatchTests(unittest.TestCase):
 def test_only_bpfloader_directive_is_disabled(self):
  src=b"service bpfloader /system/bin/bpfloader\n    class core\n    reboot_on_failure\n    oneshot\n\nservice vold /system/bin/vold\n    reboot_on_failure\n"
  out,meta=M.transform(src)
  self.assertTrue(meta["changed"]); self.assertIn(b"# a31-boot-compat: reboot_on_failure disabled",out)
  self.assertIn(b"service vold /system/bin/vold\n    reboot_on_failure",out)
 def test_already_disabled_loader_is_preserved(self):
  src=b"service bpfloader /system/bin/false\n    class core\n    oneshot\n"
  out,meta=M.transform(src)
  self.assertEqual(out,src)
  self.assertFalse(meta["changed"])
  self.assertFalse(meta["directive_found"])
 def test_missing_directive_is_idempotent(self):
  src=b"service bpfloader /system/bin/bpfloader\n    class core\n    oneshot\n"
  out,meta=M.transform(src); self.assertEqual(out,src); self.assertFalse(meta["changed"])
 def test_no_bpfloader_fails_closed(self):
  with self.assertRaises(ValueError): M.transform(b"service netd /system/bin/netd\n    class core\n")
 def test_duplicate_service_fails_closed(self):
  with self.assertRaises(ValueError): M.transform(b"service bpfloader /system/bin/bpfloader\nservice bpfloader /system/bin/bpfloader2\n")
 def test_duplicate_directive_fails_closed(self):
  with self.assertRaises(ValueError): M.transform(b"service bpfloader /system/bin/bpfloader\n    reboot_on_failure\n    reboot_on_failure\n")
 def test_does_not_touch_other_service_stanzas(self):
  src=b"service netd /system/bin/netd\n    reboot_on_failure\nservice bpfloader /system/bin/bpfloader\n    reboot_on_failure\n"
  out,_=M.transform(src); self.assertTrue(out.startswith(b"service netd /system/bin/netd\n    reboot_on_failure"))
if __name__=="__main__": unittest.main()

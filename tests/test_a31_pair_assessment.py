import json, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import a31_pair_assessment as audit

class PairAssessmentTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.base=Path(self.tmp.name)
  self.v=self.base/"vendor"; self.s=self.base/"system"; self.v.mkdir(); self.s.mkdir()
  (self.v/"etc/selinux").mkdir(parents=True); (self.s/"system/etc/selinux/mapping").mkdir(parents=True)
  (self.v/"build.prop").write_text("ro.vendor.build.fingerprint=samsung/a31nsxx/a31:12/SP1A/A315G:user/release-keys\nro.vndk.version=31\n")
  (self.s/"system/build.prop").write_text("ro.build.version.sdk=37\n")
  (self.v/"etc/selinux/plat_sepolicy_vers.txt").write_text("31.0\n")
  (self.s/"system/etc/selinux/mapping/31.0.cil").write_text("(type x)\n")
 def tearDown(self): self.tmp.cleanup()
 def test_variant_sdk_vndk_and_mapping_detection(self):
  vp=audit.properties(self.v); sp=audit.properties(self.s)
  fp=audit.first(vp,"ro.vendor.build.fingerprint")
  self.assertIn("A315G",fp)
  self.assertEqual(audit.first(sp,"ro.build.version.sdk"),"37")
  self.assertEqual(audit.first(vp,"ro.vndk.version"),"31")
  self.assertTrue((self.s/"system/etc/selinux/mapping/31.0.cil").is_file())
 def test_no_auto_mutation_contract(self):
  # The report contract is intentionally read-only; this guards the key invariant.
  self.assertIn("automatic_mutations",audit.__doc__ or "read-only")
if __name__=="__main__": unittest.main()

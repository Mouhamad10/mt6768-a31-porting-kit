import pathlib, subprocess, sys, tempfile, unittest, zipfile
TOOL=pathlib.Path(__file__).resolve().parents[1]/"apex_flatten.py"
def make_apex(p):
 with zipfile.ZipFile(p,"w",compression=zipfile.ZIP_STORED) as z:
  z.writestr("apex_manifest.pb",b"manifest"); z.writestr("apex_payload.img",b"payload"); z.writestr("apex_pubkey",b"public-key")
def make_compressed(p):
 with tempfile.TemporaryDirectory() as td:
  inner=pathlib.Path(td)/"inner.apex"; make_apex(inner)
  with zipfile.ZipFile(p,"w",compression=zipfile.ZIP_DEFLATED) as z: z.write(inner,"original_apex")
class ApexFlattenTests(unittest.TestCase):
 def run_tool(self,root,backup,report,apply=False):
  cmd=[sys.executable,str(TOOL),str(root),"--backup-dir",str(backup),"--output",str(report)]
  if apply: cmd.append("--apply")
  return subprocess.run(cmd,text=True,capture_output=True)
 def test_dry_run_is_read_only(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td)/"tree"; (root/"system/apex").mkdir(parents=True)
   src=root/"system/apex/com.example.test_compressed.apex"; make_compressed(src); before=src.read_bytes()
   p=self.run_tool(root,pathlib.Path(td)/"backup",pathlib.Path(td)/"report")
   self.assertEqual(0,p.returncode,p.stderr); self.assertEqual(before,src.read_bytes())
   self.assertFalse((root/"system/apex/com.example.test.apex").exists())
 def test_apply_and_exact_backup(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td)/"tree"; (root/"system/apex").mkdir(parents=True)
   src=root/"system/apex/com.example.test_compressed.apex"; make_compressed(src); before=src.read_bytes()
   p=self.run_tool(root,pathlib.Path(td)/"backup",pathlib.Path(td)/"report",True)
   self.assertEqual(0,p.returncode,p.stderr)
   self.assertTrue(zipfile.is_zipfile(root/"system/apex/com.example.test.apex")); self.assertFalse(src.exists())
   self.assertEqual(before,(pathlib.Path(td)/"backup/system/apex/com.example.test_compressed.apex").read_bytes())
 def test_collision_preflight_no_mutation(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td)/"tree"; (root/"system/apex").mkdir(parents=True)
   src=root/"system/apex/com.example.test_compressed.apex"; make_compressed(src); before=src.read_bytes()
   dst=root/"system/apex/com.example.test.apex"; dst.write_bytes(b"keep")
   p=self.run_tool(root,pathlib.Path(td)/"backup",pathlib.Path(td)/"report",True)
   self.assertEqual(2,p.returncode); self.assertEqual(before,src.read_bytes()); self.assertEqual(b"keep",dst.read_bytes())
 def test_invalid_container_no_mutation(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td)/"tree"; (root/"system/apex").mkdir(parents=True)
   src=root/"system/apex/com.example.test_compressed.apex"; src.write_bytes(b"bad"); before=src.read_bytes()
   p=self.run_tool(root,pathlib.Path(td)/"backup",pathlib.Path(td)/"report",True)
   self.assertEqual(2,p.returncode); self.assertEqual(before,src.read_bytes())

 def test_compressed_suffix_but_regular_apex_is_preserved(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td)/"tree"; (root/"system/apex").mkdir(parents=True)
   src=root/"system/apex/com.example.test_compressed.apex"; make_apex(src); before=src.read_bytes()
   p=self.run_tool(root,pathlib.Path(td)/"backup",pathlib.Path(td)/"report",True)
   self.assertEqual(0,p.returncode,p.stderr)
   self.assertTrue(src.exists()); self.assertEqual(before,src.read_bytes())
   self.assertFalse((root/"system/apex/com.example.test.apex").exists())
   report=__import__("json").loads((pathlib.Path(td)/"report").read_text())
   self.assertEqual("skipped_uncompressed_candidates",report["status"])
   self.assertEqual(1,len(report["skipped"]))
if __name__=="__main__": unittest.main()

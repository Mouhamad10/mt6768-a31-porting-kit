import os,tempfile,pathlib,subprocess,json,unittest
ENGINE=pathlib.Path(__file__).resolve().parents[1]/"compat_engine.py"
class EngineTests(unittest.TestCase):
 def run_engine(self,root,cwd,density="420"):
  env=os.environ.copy();env["SYSROOT"]=str(root);env["LCD_DENSITY"]=density
  subprocess.run(["python3",str(ENGINE)],cwd=cwd,env=env,check=True,capture_output=True)
  return json.loads((pathlib.Path(cwd)/"compat-report.json").read_text())
 def test_density_idempotence_and_five_stages(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);(root/"system").mkdir();p=root/"system"/"build.prop";p.write_text("ro.build.id=test\n")
   data=self.run_engine(root,td);self.assertIn("ro.sf.lcd_density=420",p.read_text());first=p.read_text()
   self.run_engine(root,td);self.assertEqual(first,p.read_text());self.assertEqual(5,len(data["stages"]))
 def test_conditional_detection(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);(root/"system").mkdir();(root/"system"/"build.prop").write_text("ro.build.id=test\n")
   (root/"system"/"foo_compressed.apex").write_bytes(b"x");(root/"system"/"netbpfload").write_bytes(b"x")
   (root/"system"/"platform.xml").write_text('<permissions><group gid="unknown_test"/></permissions>')
   data=self.run_engine(root,td)
   stages={x["stage"]:x for x in data["stages"]}
   self.assertEqual("needs-review",stages["2-bpf-network"]["status"])
   self.assertEqual("needs-review",stages["3-apex"]["status"])
   self.assertIn("unknown_test",json.dumps(stages["5-validation"]))
if __name__=="__main__":unittest.main()

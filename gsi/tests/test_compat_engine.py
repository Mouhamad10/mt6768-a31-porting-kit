import os,tempfile,pathlib,subprocess,json,unittest
ENGINE=pathlib.Path(__file__).resolve().parents[1]/"compat_engine.py"
class EngineTests(unittest.TestCase):
 def test_density_and_idempotence(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);(root/"system").mkdir();p=root/"system"/"build.prop";p.write_text("ro.build.id=test\n")
   env=os.environ.copy();env["SYSROOT"]=td;env["LCD_DENSITY"]="420"
   subprocess.run(["python3",str(ENGINE)],cwd=td,env=env,check=True,capture_output=True)
   self.assertIn("ro.sf.lcd_density=420",p.read_text());first=p.read_text()
   subprocess.run(["python3",str(ENGINE)],cwd=td,env=env,check=True,capture_output=True)
   self.assertEqual(first,p.read_text())
   self.assertEqual(5,len(json.loads((pathlib.Path(td)/"compat-report.json").read_text())["stages"]))
if __name__=="__main__":unittest.main()

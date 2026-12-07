import pathlib, subprocess, unittest, yaml

ROOT=pathlib.Path(__file__).resolve().parents[1]
WORKFLOW=ROOT/'.github/workflows/gsi-port.yml'

class GsiWorkflowTests(unittest.TestCase):
 def test_workflow_yaml_and_embedded_shell_syntax(self):
  data=yaml.safe_load(WORKFLOW.read_text())
  self.assertIsInstance(data,dict)
  jobs=data.get('jobs',{})
  self.assertIn('port',jobs)
  steps=jobs['port'].get('steps',[])
  scripts=[step['run'] for step in steps if isinstance(step,dict) and isinstance(step.get('run'),str)]
  self.assertGreaterEqual(len(scripts),5)
  for index,script in enumerate(scripts):
   result=subprocess.run(['bash','-n'],input=script,text=True,capture_output=True)
   self.assertEqual(result.returncode,0,f"shell syntax error in workflow run step {index}: {result.stderr}")
 def test_workflow_preserves_unknown_filesystems_and_sizes_ext4_dynamically(self):
  text=WORKFLOW.read_text()
  self.assertIn('SRC=passthrough',text)
  self.assertIn('Passthrough SHA256 verified',text)
  self.assertIn('TREE_BYTES="$(sudo du -sb sysroot',text)
  self.assertNotIn('truncate -s 7G',text)
  self.assertIn('7z',text)
  self.assertIn('if [ -s "$OUT-lz4.img" ]; then mv',text)
  self.assertIn('SRC=(mount|tree)',text)
 def test_erofs_builds_and_verifies_lz4_and_lz4hc_variants(self):
  text=WORKFLOW.read_text()
  self.assertIn('mkfs.erofs -zlz4hc "$OUT.img" sysroot',text)
  self.assertIn('mkfs.erofs -zlz4 "$OUT-lz4.img" sysroot',text)
  self.assertIn('verify-root-lz4',text)
  self.assertIn('dist/$OUT-lz4.img',text)
  self.assertIn('https://${SRV}.gofile.io/contents/uploadfile',text)
  self.assertNotIn('https://\\${SRV}.gofile.io',text)
 def test_image_sha256_summary_avoids_shell_command_substitution(self):
  text=WORKFLOW.read_text()
  self.assertIn("printf 'SHA256: %s\\n' \"$SHA\"",text)
  self.assertNotIn('echo "SHA256: `$SHA`"',text)
if __name__=='__main__':unittest.main()

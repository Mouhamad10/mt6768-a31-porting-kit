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
if __name__=='__main__':unittest.main()

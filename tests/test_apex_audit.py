import pathlib, tempfile, unittest, zipfile
from tools.apex_audit import audit_tree

class ApexAuditTests(unittest.TestCase):
 def test_flat_apex_structure_and_no_mutation(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);p=root/'com.example.apex'
   with zipfile.ZipFile(p,'w') as z:
    z.writestr('apex_manifest.pb',b'manifest');z.writestr('apex_payload.img',b'payload');z.writestr('apex_pubkey',b'key')
   before=p.read_bytes();r=audit_tree(root)
   self.assertEqual(r['count'],1);self.assertEqual(r['items'][0]['status'],'structurally-complete')
   self.assertTrue(r['items'][0]['payload_present']);self.assertEqual(p.read_bytes(),before)
 def test_capex_wrapper_is_retained_as_capex(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);p=root/'com.example.capex'
   with zipfile.ZipFile(p,'w') as z:z.writestr('original_apex',b'opaque nested apex bytes')
   r=audit_tree(root);self.assertEqual(r['items'][0]['container'],'capex')
   self.assertEqual(r['items'][0]['status'],'compressed-apex-wrapper')
 def test_incomplete_and_nonzip_apex_are_reported_not_rewritten(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);p=root/'broken.apex';p.write_bytes(b'not-an-apex')
   r=audit_tree(root);self.assertEqual(r['items'][0]['status'],'opaque')
   self.assertTrue(r['items'][0]['errors']);self.assertEqual(p.read_bytes(),b'not-an-apex')
if __name__=='__main__':unittest.main()

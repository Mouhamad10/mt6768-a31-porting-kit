import pathlib, tempfile, unittest, importlib.util
TOOL=pathlib.Path(__file__).resolve().parents[1]/"tools/platform_xml_gid_patch.py"
SPEC=importlib.util.spec_from_file_location("gidpatch",TOOL); M=importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(M)
class PlatformGidPatchTests(unittest.TestCase):
 def test_removes_only_unknown_group_and_preserves_known(self):
  src=b'<permissions>\n <permission name="x"><group gid="inet"/><group gid="ghost"/></permission>\n</permissions>\n'
  out,removed=M.transform(src,{"inet"},{"3003"})
  self.assertEqual(removed,["ghost"]); self.assertIn(b'gid="inet"',out); self.assertNotIn(b'ghost',out)
 def test_numeric_gid_is_valid(self):
  out,removed=M.transform(b'<permissions><group gid="3003"/></permissions>',set(),{"3003"})
  self.assertEqual(removed,[]); self.assertIn(b'3003',out)
 def test_malformed_xml_fails_closed(self):
  with self.assertRaises(Exception): M.transform(b'<permissions><group gid="ghost">',set(),set())
 def test_idempotent(self):
  src=b'<permissions><group gid="ghost"/></permissions>'
  once,removed=M.transform(src,set(),set()); twice,removed2=M.transform(once,set(),set())
  self.assertEqual(once,twice); self.assertEqual(removed2,[])
 def test_group_database_parsing(self):
  with tempfile.TemporaryDirectory() as td:
   p=pathlib.Path(td)/"group";p.write_text("inet:x:3003:\n# comment\n")
   names,ids=M.known_groups([p]);self.assertIn("inet",names);self.assertIn("3003",ids)
if __name__=="__main__": unittest.main()

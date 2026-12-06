import hashlib,json,pathlib,subprocess,tempfile,unittest,os,importlib.util
ROOT=pathlib.Path(__file__).resolve().parents[1]; TOOL=ROOT/'tools/system_patch.py'
SPEC=importlib.util.spec_from_file_location('system_patch_module',TOOL)
PATCHMOD=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(PATCHMOD)
class PatchTest(unittest.TestCase):
 def test_apply_rollback_hash_guard(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); p=root/'system/build.prop';p.parent.mkdir();p.write_text('ro.foo=old\n')
   patch=root/'patch.json';patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'system/build.prop','key':'ro.foo','value':'new','expected_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}]}))
   manifest=root/'rollback.json'
   subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch),'--rollback-manifest',str(manifest)],check=True)
   self.assertEqual(p.read_text(),'ro.foo=new\n')
   subprocess.run(['python3',str(TOOL),'verify',str(root),str(manifest)],check=True)
   subprocess.run(['python3',str(TOOL),'rollback',str(root),str(manifest)],check=True)
   self.assertEqual(p.read_text(),'ro.foo=old\n')


 def test_apply_postwrite_mismatch_triggers_verified_automatic_rollback(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);p=root/'build.prop';p.write_text('x=before\\n')
   patch=root/'patch.json';patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'build.prop','key':'x','value':'after','expected_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}]}))
   real_atomic=PATCHMOD.atomic_write;calls={'count':0}
   def corrupt_first_write(path,data):
    calls['count']+=1
    if calls['count']==1:
     return real_atomic(path,data+b'# injected post-write corruption\\n')
    return real_atomic(path,data)
   PATCHMOD.atomic_write=corrupt_first_write
   try:
    with self.assertRaisesRegex(IOError,'post-apply SHA-256 verification failed'):
     PATCHMOD.apply(root,patch,root/'rollback.json')
   finally:
    PATCHMOD.atomic_write=real_atomic
   self.assertEqual(p.read_text(),'x=before\\n')

 def test_post_apply_verification_detects_tampering(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);p=root/'build.prop';p.write_text('ro.foo=old\\n')
   patch=root/'patch.json';patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'build.prop','key':'ro.foo','value':'new','expected_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}]}))
   manifest=root/'rollback.json'
   subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch),'--rollback-manifest',str(manifest)],check=True)
   p.write_text('ro.foo=unexpected\\n')
   result=subprocess.run(['python3',str(TOOL),'verify',str(root),str(manifest)],capture_output=True)
   self.assertNotEqual(result.returncode,0)
   self.assertEqual(p.read_text(),'ro.foo=unexpected\\n')
   rollback=subprocess.run(['python3',str(TOOL),'rollback',str(root),str(manifest)],capture_output=True)
   self.assertNotEqual(rollback.returncode,0)
   self.assertEqual(p.read_text(),'ro.foo=unexpected\\n')

 def test_apply_preserves_file_mode_and_owner(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);p=root/'build.prop';p.write_text('x=y\n');p.chmod(0o644)
   before=p.stat();patch=root/'patch.json'
   patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'build.prop','key':'x','value':'z','expected_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}]}))
   subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch),'--rollback-manifest',str(root/'rb.json')],check=True)
   after=p.stat()
   self.assertEqual(after.st_mode & 0o7777,before.st_mode & 0o7777)
   self.assertEqual((after.st_uid,after.st_gid),(before.st_uid,before.st_gid))

 def test_hardlinked_target_is_rejected_without_modifying_links(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);p=root/'build.prop';q=root/'other.prop';p.write_text('x=y\n');os.link(p,q)
   patch=root/'patch.json'
   patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'build.prop','key':'x','value':'z','expected_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}]}))
   r=subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch)],capture_output=True)
   self.assertNotEqual(r.returncode,0)
   self.assertEqual(p.read_text(),'x=y\n')
   self.assertEqual(q.read_text(),'x=y\n')
   self.assertEqual(p.stat().st_ino,q.stat().st_ino)

 def test_hash_precondition(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);p=root/'build.prop';p.write_text('x=y\n')
   patch=root/'patch.json';patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'build.prop','key':'x','value':'z','expected_sha256':'wrong'}]}))
   self.assertNotEqual(subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch)],capture_output=True).returncode,0)

 def test_preflight_failure_does_not_modify_first_file(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);a=root/'a.prop';b=root/'b.prop';a.write_text('a=1\n');b.write_text('b=2\n')
   patch=root/'patch.json';patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'a.prop','key':'a','value':'3','expected_sha256':hashlib.sha256(a.read_bytes()).hexdigest()},{'op':'set_property','path':'b.prop','key':'b','value':'4','expected_sha256':'bad'}]}))
   r=subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch)],capture_output=True)
   self.assertNotEqual(r.returncode,0);self.assertEqual(a.read_text(),'a=1\n')
 def test_duplicate_active_keys_collapse(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);p=root/'x.prop';p.write_text('x=old\nx=stale\n#x=comment\n')
   patch=root/'patch.json';patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'x.prop','key':'x','value':'new','expected_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}]}))
   subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch),'--rollback-manifest',str(root/'rb.json')],check=True)
   self.assertEqual(p.read_text(),'x=new\n#x=comment\n')

 def test_path_escape_symlink_is_rejected(self):
  with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as outside:
   root=pathlib.Path(td);target=pathlib.Path(outside)/'secret.prop';target.write_text('x=1\n')
   (root/'link').symlink_to(target)
   patch=root/'patch.json';patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'link','key':'x','value':'2','expected_sha256':hashlib.sha256(target.read_bytes()).hexdigest()}]}))
   r=subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch)],capture_output=True)
   self.assertNotEqual(r.returncode,0);self.assertEqual(target.read_text(),'x=1\n')

 def test_internal_symlink_path_is_rejected_without_patching_target(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);target=root/'real.prop';target.write_text('x=1\\n')
   (root/'alias.prop').symlink_to(target.name)
   patch=root/'patch.json'
   patch.write_text(json.dumps({'schema':'a31-system-patch-v1','operations':[{'op':'set_property','path':'alias.prop','key':'x','value':'2','expected_sha256':hashlib.sha256(target.read_bytes()).hexdigest()}]}))
   r=subprocess.run(['python3',str(TOOL),'apply',str(root),str(patch)],capture_output=True)
   self.assertNotEqual(r.returncode,0)
   self.assertIn(b'symlinks',r.stderr)
   self.assertEqual(target.read_text(),'x=1\\n')

if __name__=='__main__':unittest.main()

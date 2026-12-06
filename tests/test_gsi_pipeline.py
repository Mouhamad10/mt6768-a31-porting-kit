import json,pathlib,tempfile,unittest
from tools.gsi_pipeline import run_pipeline
class PipelineTests(unittest.TestCase):
 def test_pipeline_report_unknown_preserved(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'input.bin';src.write_bytes(b'unknown payload')
   out=root/'report'
   r=run_pipeline(src,out,1024)
   self.assertEqual(r['schema'],'a31-gsi-pipeline-report-v5')
   self.assertEqual(r['normalization']['filesystem_hint'],'unknown')
   self.assertEqual(r['readiness']['compatibility_assessment'],'insufficient_evidence')
   self.assertEqual(r['readiness']['boot_test'],'not_performed')
   self.assertTrue((out/'pipeline-report.json').is_file())
   self.assertEqual((out/'normalized/system.img').read_bytes(),src.read_bytes())
 def test_optional_tree_audit(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'payload';src.write_bytes(b'unknown')
   tree=root/'tree';tree.mkdir();(tree/'build.prop').write_text('ro.build.version.release=16\n')
   out=root/'out'
   r=run_pipeline(src,out,1024,tree)
   self.assertIsNotNone(r['system_tree_audit'])
   self.assertEqual(r['system_tree_audit']['file_count'],1)
   self.assertTrue((out/'system-tree-audit.json').is_file())
   self.assertFalse(r['readiness']['elf_and_vintf_comparisons'])
   self.assertEqual(r['readiness']['boot_test'],'not_performed')
 def test_extract_and_supplied_tree_mutually_exclusive(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'payload';src.write_bytes(b'x')
   tree=root/'tree';tree.mkdir();out=root/'out'
   with self.assertRaises(ValueError):run_pipeline(src,out,100,tree,True)
 def test_dynamic_super_routes_selected_system_partition_into_pipeline(self):
  import json,os
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'super.img';b=bytearray(8192);b[4096:4100]=bytes.fromhex('67446c61');src.write_bytes(b)
   bindir=root/'bin';bindir.mkdir()
   metadata={'block_devices':[{'name':'super','size':'8192','block_size':'4096'}],'partitions':[{'name':'system_a','group_name':'main','size':'8192','is_dynamic':True},{'name':'system_b','group_name':'main','size':'8192','is_dynamic':True},{'name':'vendor_a','group_name':'main','size':'4096','is_dynamic':True},{'name':'vendor_b','group_name':'main','size':'4096','is_dynamic':True},{'name':'system_ext_a','group_name':'main','size':'4096','is_dynamic':True},{'name':'system_ext_b','group_name':'main','size':'4096','is_dynamic':True}]}
   (bindir/'lpdump').write_text("""#!/usr/bin/env python3
import os
print(os.environ['LP_FIXTURE'])
""")
   (bindir/'lpunpack').write_text("""#!/usr/bin/env python3
import json,os,pathlib,sys
args=sys.argv[1:];out=pathlib.Path(args[-1]);out.mkdir(parents=True,exist_ok=True)
meta=json.loads(os.environ['LP_FIXTURE'])
for name in [x.split('=',1)[1] for x in args if x.startswith('--partition=')]:
 item=next(x for x in meta['partitions'] if x['name']==name)
 data=bytearray(int(item['size']));data[1080:1082]=bytes.fromhex('53ef')
 (out/(name+'.img')).write_bytes(data)
""")
   for tool in ('lpdump','lpunpack'):(bindir/tool).chmod(0o755)
   env={'PATH':str(bindir)+os.pathsep+os.environ['PATH'],'LP_FIXTURE':json.dumps(metadata)}
   out=root/'out'
   with patch.dict(os.environ,env):
    report=run_pipeline(src,out,16*1024**3,super_image=True,lp_slot=1,lp_partition='system_b',lp_extra_partitions=['system_ext_b'])
   self.assertEqual(report['input_container'],'android_dynamic_super')
   self.assertEqual(report['super_extraction']['status'],'PASS')
   self.assertEqual(report['normalization']['status'],'BYPASSED')
   self.assertEqual(report['normalization']['selected_partition'],'system_b')
   self.assertFalse(report['readiness']['input_normalized'])
   self.assertTrue(report['readiness']['system_partition_extracted'])
   self.assertEqual(report['filesystem_inspection']['filesystem'],'ext4')
   self.assertTrue((out/'super-partitions'/'system_b.img').is_file())
   self.assertFalse((out/'super-partitions'/'vendor_b.img').exists())
   self.assertTrue(report['readiness']['system_ext_partition_extracted'])
   self.assertFalse(report['readiness']['system_ext_merge_performed'])
   self.assertEqual(report['system_ext']['merge_status'],'NOT_PERFORMED')
   self.assertTrue((out/'super-partitions'/'system_ext_b.img').is_file())

 def test_primary_lp_partition_must_be_system(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'super.img';src.write_bytes(b'x'*8192);out=root/'out'
   with self.assertRaisesRegex(ValueError,'primary LP partition must be system'):
    run_pipeline(src,out,1024,super_image=True,lp_partition='vendor_a')
   self.assertFalse(out.exists())

 def test_unsafe_lp_extra_partition_is_rejected_before_output_creation(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'super.img';src.write_bytes(b'x'*8192);out=root/'out'
   with self.assertRaisesRegex(ValueError,'safe exact metadata names'):
    run_pipeline(src,out,1024,super_image=True,lp_extra_partitions=['../vendor'])
   self.assertFalse(out.exists())
 def test_lp_slot_validation_accepts_only_unsigned_32bit_range(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'super.img';src.write_bytes(b'x'*8192)
   with self.assertRaisesRegex(ValueError,'unsigned 32-bit integer'):
    run_pipeline(src,root/'out',1024,super_image=True,lp_slot=-1)

 def test_output_symlink_is_rejected_without_touching_target(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'source';src.write_bytes(b'x')
   target=root/'target';target.mkdir();(target/'keep').write_text('safe')
   out=root/'link';out.symlink_to(target,target_is_directory=True)
   with self.assertRaisesRegex(ValueError,'must not be a symlink'):run_pipeline(src,out,100)
   self.assertEqual((target/'keep').read_text(),'safe')
 def test_nonempty_output_directory_is_not_reused(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'source';src.write_bytes(b'x')
   out=root/'out';out.mkdir();(out/'keep').write_text('safe')
   with self.assertRaisesRegex(ValueError,'absent or empty'):run_pipeline(src,out,100)
   self.assertEqual((out/'keep').read_text(),'safe')

 def test_overlap_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'source';src.write_bytes(b'x')
   with self.assertRaises(ValueError):run_pipeline(src,root,100)

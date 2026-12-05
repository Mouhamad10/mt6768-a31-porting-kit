import pathlib, tempfile, unittest, sys, zipfile, subprocess
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'tools'))
from a31_system_repair import ensure_inet_mapping, round1_linker, round2_hal, round3_apex_bpf, scan_apex_payloads
class RepairTests(unittest.TestCase):
 def test_inet_mapping_added_once_and_backup_created(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); p=root/'etc/permissions/platform.xml'; p.parent.mkdir(parents=True)
   p.write_text('<?xml version="1.0"?>\n<permissions>\n</permissions>\n')
   backup=root/'backup'; a=ensure_inet_mapping(p,backup)
   self.assertEqual('patched',a['status']); self.assertTrue(pathlib.Path(a['backup']).is_file())
   self.assertIn('<group gid="inet"/>',p.read_text())
   b=ensure_inet_mapping(p,backup); self.assertEqual('already-correct',b['status'])
   self.assertEqual(1,p.read_text().count('gid="inet"'))
 def test_existing_internet_permission_preserved(self):
  with tempfile.TemporaryDirectory() as td:
   p=pathlib.Path(td)/'platform.xml'; p.write_text('<permissions>\n  <permission name="android.permission.INTERNET">\n  </permission>\n</permissions>\n')
   a=ensure_inet_mapping(p,None); self.assertEqual('patched',a['status'])
   self.assertIn('android.permission.INTERNET',p.read_text()); self.assertIn('gid="inet"',p.read_text())
 def test_invalid_xml_blocked_without_mutation(self):
  with tempfile.TemporaryDirectory() as td:
   p=pathlib.Path(td)/'platform.xml'; p.write_text('<permissions>')
   before=p.read_bytes(); a=ensure_inet_mapping(p,None)
   self.assertEqual('blocked-invalid-xml',a['status']); self.assertEqual(before,p.read_bytes())
 def test_linker_audit_read_only(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); p=root/'etc/ld.config.txt'; p.parent.mkdir(parents=True); p.write_text('[namespace.default]\nnamespace.default.search.paths = /system/lib64\n')
   before=p.read_bytes(); r=round1_linker(root); self.assertEqual(1,len(r['config_files'])); self.assertEqual(before,p.read_bytes())
 def test_hal_audit_no_mutation(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); p=root/'etc/vintf/manifest.xml'; p.parent.mkdir(parents=True); p.write_text('<manifest><hal name="android.hardware.foo"><version>1.0</version></hal></manifest>')
   before=p.read_bytes(); r=round2_hal(root); self.assertEqual(1,len(r['target_vintf'])); self.assertEqual([],r['actions_taken']); self.assertEqual(before,p.read_bytes())
 def test_apex_and_bpf_inventory_never_mutates(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); apex=root/'apex/com.demo.apex'; apex.parent.mkdir()
   with zipfile.ZipFile(apex,'w') as z:
    for n in ('apex_manifest.pb','apex_payload.img','apex_pubkey'): z.writestr(n,b'x')
   before=apex.read_bytes(); r=round3_apex_bpf(root)
   self.assertEqual('structurally-complete',r['apex_capex'][0]['status']); self.assertFalse(r['kernel_config_supplied']); self.assertEqual(before,apex.read_bytes())
 def test_vendor_vintf_versions_are_parsed_and_compared(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); system=root/'system'; vendor=root/'vendor'
   (system/'etc/vintf').mkdir(parents=True); (vendor/'etc/vintf').mkdir(parents=True)
   xml='<manifest><hal format="hidl" name="android.hardware.foo"><transport>hwbinder</transport><version>1.0</version><interface name="IFoo"><instance>default</instance></interface></hal></manifest>'
   (system/'etc/vintf/manifest.xml').write_text(xml)
   (vendor/'etc/vintf/manifest.xml').write_text(xml.replace('1.0','2.0'))
   r=round2_hal(system,vendor)
   self.assertEqual('a31-hal-compat-evidence-v3',r['schema'])
   self.assertEqual(['1.0'],r['target_vintf'][0]['versions'])
   self.assertEqual('hwbinder',r['target_vintf'][0]['transport'])
   self.assertEqual(1,len(r['vendor_comparison']['system_only_manifest_hal']))
   self.assertEqual(1,len(r['vendor_comparison']['vendor_only_manifest_hal']))
 def test_a31_defconfig_is_reference_only_and_reports_bpf_gaps(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); cfg=root/'a31_defconfig'
   cfg.write_text('CONFIG_BPF=y\nCONFIG_BPF_SYSCALL=y\nCONFIG_BPF_JIT=y\nCONFIG_CGROUP_BPF=y\nCONFIG_NET_CLS_BPF=y\n# CONFIG_NET_ACT_BPF is not set\n')
   r=round3_apex_bpf(root,kernel_defconfig=cfg)
   self.assertTrue(r['kernel_defconfig_supplied'])
   self.assertFalse(r['kernel_defconfig']['is_final_build_config'])
   self.assertEqual('y',r['kernel_defconfig']['values']['CONFIG_BPF'])
   self.assertEqual('not-set',r['kernel_defconfig']['values']['CONFIG_NET_ACT_BPF'])
   self.assertIn('CONFIG_NET_ACT_BPF is disabled in the selected A31 defconfig',r['reference_defconfig_gaps'])
 def test_fcm_target_level_requires_exact_framework_matrix_level(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); system=root/'system'; vendor=root/'vendor'
   (system/'etc/vintf').mkdir(parents=True); (vendor/'etc/vintf').mkdir(parents=True)
   (system/'etc/vintf/compatibility_matrix.7.xml').write_text('<compatibility-matrix version="1.0" type="framework" level="7"><hal><name>android.hardware.foo</name></hal></compatibility-matrix>')
   (vendor/'etc/vintf/manifest.xml').write_text('<manifest version="4.0" type="device" target-level="4"><hal><name>vendor.example.foo</name></hal></manifest>')
   r=round2_hal(system,vendor)
   f=r['vendor_comparison']['vintf_fcm_match']
   self.assertEqual('4',f['device_target_level'])
   self.assertEqual(['7'],list(f['available_framework_matrix_levels'].values()))
   self.assertEqual('no-exact-framework-matrix',f['status'])
   self.assertEqual('high',f['severity'])
 def test_vintf_root_attributes_preserve_target_fcm_level(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); p=root/'etc/vintf/manifest.xml'; p.parent.mkdir(parents=True)
   p.write_text('<manifest version="1.0" type="device" target-level="6"><hal name="vendor.example.foo"><version>1.0</version></hal></manifest>')
   r=round2_hal(root)
   self.assertEqual('6',r['target_vintf'][0]['root_attributes']['target-level'])
 def test_hal_audit_records_broken_library_symlink_without_crashing(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); libdir=root/'system/lib64'; libdir.mkdir(parents=True)
   link=libdir/'libvendor_hal.so'; link.symlink_to('missing-target.so')
   r=round2_hal(root)
   broken=[x for x in r['target_hal_elf'] if x['basename']=='libvendor_hal.so']
   self.assertEqual(1,len(broken))
   self.assertEqual('broken-symlink',broken[0]['readelf_status'])
   self.assertEqual('missing-target.so',broken[0]['symlink_target'])
 def test_vintf_child_name_is_parsed_and_matrix_is_separated(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); p=root/'etc/vintf/manifest.xml'; p.parent.mkdir(parents=True)
   p.write_text('<manifest><hal><name>android.hardware.foo</name><fqname>IFoo/default</fqname></hal></manifest>')
   m=root/'etc/vintf/compatibility_matrix.xml'
   m.write_text('<compatibility-matrix><hal><name>android.hardware.bar</name><version>1.0</version></hal></compatibility-matrix>')
   r=round2_hal(root)
   by_kind={x['kind']:x for x in r['target_vintf']}
   self.assertEqual('android.hardware.foo',by_kind['manifest']['package'])
   self.assertEqual('matrix',by_kind['matrix']['kind'])
 def test_bpf_extension_objects_are_inventoried(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); p=root/'system/etc/bpf/netd/test_prog.bpf'; p.parent.mkdir(parents=True)
   p.write_bytes(b'not-an-elf-fixture')
   r=round3_apex_bpf(root)
   self.assertEqual(1,len(r['bpf_objects']))
   self.assertEqual('.bpf',r['bpf_objects'][0]['extension'])
   self.assertFalse(r['bpf_objects'][0]['elf'])
 def test_vintf_discovery_follows_symlinked_vintf_directory(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); real=root/'real-vintf'; real.mkdir()
   (real/'manifest.xml').write_text('<manifest><hal name="android.hardware.foo"><version>1.0</version></hal></manifest>')
   (root/'etc').mkdir(); (root/'etc/vintf').symlink_to(real,target_is_directory=True)
   r=round2_hal(root)
   self.assertEqual(1,len(r['target_vintf']))
 def test_hal_library_comparison_is_split_by_abi(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); system=root/'system'; vendor=root/'vendor'
   (system/'lib').mkdir(parents=True); (system/'lib64').mkdir(parents=True)
   (vendor/'lib').mkdir(parents=True); (vendor/'lib64').mkdir(parents=True)
   # The files are non-ELF placeholders; basename presence must not cross ABI buckets.
   (system/'lib/libaudio_hal.so').write_bytes(b'32')
   (system/'lib64/libaudio_hal.so').write_bytes(b'64')
   (vendor/'lib/libaudio_hal.so').write_bytes(b'32')
   r=round2_hal(system,vendor)
   self.assertEqual('a31-hal-compat-evidence-v3',r['schema'])
   self.assertEqual([],r['vendor_comparison']['system_candidate_library_basenames_absent_from_vendor_tree_by_abi'].get('32-bit',[]))
 def test_vintf_comparison_keeps_aidl_interface_instances_distinct(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); system=root/'system'; vendor=root/'vendor'
   (system/'etc/vintf').mkdir(parents=True); (vendor/'etc/vintf').mkdir(parents=True)
   (system/'etc/vintf/manifest.xml').write_text('<manifest><hal><name>android.hardware.foo</name><version>1.0</version><interface><name>IFoo</name><instance>default</instance></interface></hal></manifest>')
   (vendor/'etc/vintf/manifest.xml').write_text('<manifest><hal><name>android.hardware.foo</name><version>1.0</version><interface><name>IFoo</name><instance>camera</instance></interface></hal></manifest>')
   r=round2_hal(system,vendor); comp=r['vendor_comparison']
   self.assertEqual(1,len(comp['system_only_manifest_hal']))
   self.assertEqual(1,len(comp['vendor_only_manifest_hal']))
   self.assertEqual('IFoo',comp['system_only_manifest_hal'][0]['interfaces'][0]['name'])
   self.assertEqual(['default'],comp['system_only_manifest_hal'][0]['interfaces'][0]['instances'])
   self.assertEqual(['camera'],comp['vendor_only_manifest_hal'][0]['interfaces'][0]['instances'])
 def test_bpf_config_assessment_flags_only_observed_disabled_features(self):
  from a31_system_repair import assess_bpf_config
  objs=[{'sections':['kprobe/dma_b','tp_btf/sched_switch','iter/dmabuf','fuse/media','schedcls/ingress','tracepoint/sched/sched_switch','sockops/established','.BTF','.BTF.ext']}]
  cfg={'CONFIG_KPROBES':'not-set','CONFIG_DEBUG_INFO_BTF':'not-present-in-defconfig','CONFIG_FUSE_FS':'y','CONFIG_NET_CLS_BPF':'y','CONFIG_BPF_EVENTS':'y'}
  r=assess_bpf_config(objs,cfg)
  self.assertEqual(1,r['program_section_prefix_counts']['kprobe'])
  self.assertEqual(1,r['program_section_prefix_counts']['tp_btf'])
  self.assertEqual({'CONFIG_KPROBES','CONFIG_DEBUG_INFO_BTF'},{x['config'] for x in r['feature_mismatches']})
  core=assess_bpf_config([{'sections':objs[0]['sections']+['sockops/rto_init']}],{'CONFIG_BPF':'not-set','CONFIG_BPF_SYSCALL':'not-set','CONFIG_KPROBES':'y','CONFIG_DEBUG_INFO_BTF':'y','CONFIG_FUSE_FS':'y','CONFIG_NET_CLS_BPF':'y','CONFIG_BPF_EVENTS':'y','CONFIG_CGROUP_BPF':'not-set'})
  self.assertTrue({'CONFIG_BPF','CONFIG_BPF_SYSCALL','CONFIG_CGROUP_BPF'}.issubset({x['config'] for x in core['feature_mismatches']}))
 def test_apex_payload_scan_mounts_readonly_and_indexes_libraries(self):
  import a31_system_repair
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); apex=root/'apex/com.android.runtime.apex'; apex.parent.mkdir(parents=True)
   with zipfile.ZipFile(apex,'w') as z: z.writestr('apex_payload.img',b'fixture-payload')
   original=apex.read_bytes()
   def fake_run(args,**kwargs):
    if args[0]=='mount':
     mountpoint=pathlib.Path(args[-1]); lib=mountpoint/'lib64/libapexfixture.so'; lib.parent.mkdir(parents=True,exist_ok=True); lib.write_bytes(b'ELF fixture')
     cfg=mountpoint/'etc/ld.config.txt'; cfg.parent.mkdir(parents=True,exist_ok=True); cfg.write_text('[namespace.default]\n')
     return a31_system_repair.subprocess.CompletedProcess(args,0,'','')
    return a31_system_repair.subprocess.CompletedProcess(args,0,'','')
   with patch.object(a31_system_repair.subprocess,'run',side_effect=fake_run):
    result=a31_system_repair.scan_apex_payloads(root)
   self.assertEqual(1,result['mounted_payloads'])
   self.assertIn('libapexfixture.so',result['providers_by_abi']['64-bit'])
   self.assertEqual('etc/ld.config.txt',result['linker_config_files'][0]['path'])
   self.assertEqual(1,len(result['runtime_linker_sections']))
   self.assertEqual(original,apex.read_bytes())
 def test_apex_payload_scan_streams_mounts_and_skips_missing_linker_config_safely(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td)
   for name,payload in [('plain.apex',b'plain-payload'),('runtime.apex',b'linker-payload')]:
    with zipfile.ZipFile(root/name,'w') as z: z.writestr('apex_payload.img',payload)
   calls=[]
   def fake_run(cmd,**kwargs):
    calls.append(list(cmd))
    if cmd[0]=='mount':
     image=pathlib.Path(cmd[-2]); mountpoint=pathlib.Path(cmd[-1])
     self.assertIn('ro',cmd[4]); self.assertIn('noexec',cmd[4])
     (mountpoint/'lib64').mkdir(parents=True,exist_ok=True)
     (mountpoint/'lib64/libexample.so').write_bytes(b'\x7fELF')
     if b'linker' in image.read_bytes():
      (mountpoint/'etc').mkdir(exist_ok=True)
      (mountpoint/'etc/ld.config.txt').write_text('namespace.default.isolated = false\n')
     return subprocess.CompletedProcess(cmd,0,'','')
    if cmd[0]=='umount': return subprocess.CompletedProcess(cmd,0,'','')
    raise AssertionError(cmd)
   with patch('a31_system_repair.subprocess.run',side_effect=fake_run), patch('linker_namespace_audit.scan',return_value={'sections':[{'section':'namespace.default'}]}):
    result=scan_apex_payloads(root)
   self.assertEqual(2,result['candidate_payloads'])
   self.assertEqual(2,result['mounted_payloads'])
   self.assertEqual(['libexample.so'],result['providers_by_abi']['64-bit'])
   self.assertEqual(1,len(result['linker_config_files']))
   self.assertEqual(1,len(result['runtime_linker_sections']))
   self.assertEqual(2,sum(1 for x in calls if x[0]=='umount'))
   self.assertEqual([],result['errors'])
if __name__=='__main__': unittest.main()

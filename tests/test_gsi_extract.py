import gzip, pathlib, tempfile, zipfile, unittest, lzma, io, shutil, subprocess
from unittest.mock import patch
from tools.gsi_extract import normalize, sparse_size
class ExtractTests(unittest.TestCase):
 def payload(self):
  b=bytearray(4096);b[1080:1082]=bytes.fromhex('53ef');return bytes(b)
 def test_zip_safe_member_and_report(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);z=root/'gsi.zip';out=root/'out'
   with zipfile.ZipFile(z,'w') as a:
    a.writestr('../../escape.txt','unsafe');a.writestr('nested/system.img',self.payload());a.writestr('boot.img',b'boot')
   r=normalize(z,out);self.assertEqual(r['selected_member'],'nested/system.img');self.assertEqual(r['filesystem_hint'],'ext4')
   self.assertFalse((root/'escape.txt').exists());self.assertEqual((out/'system.img').read_bytes(),self.payload())
   self.assertFalse(r['filesystem_contents_extracted']);self.assertTrue((out/'extract-report.json').is_file())
 def test_unknown_raw_preserved(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'input';s.write_bytes(b'opaque');r=normalize(s,root/'out')
   self.assertEqual(r['filesystem_hint'],'unknown');self.assertEqual((root/'out/system.img').read_bytes(),s.read_bytes())
 def test_gzip_normalized(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'payload.gz';s.write_bytes(gzip.compress(self.payload()));r=normalize(s,root/'out')
   self.assertEqual(r['transformations'],['gzip']);self.assertEqual((root/'out/system.img').read_bytes(),self.payload())
 def test_zstd_normalized(self):
  if not shutil.which('zstd'):self.skipTest('zstd CLI unavailable')
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);raw=root/'system.img';src=root/'system.img.zst'
   raw.write_bytes(self.payload())
   subprocess.run(['zstd','-q','-f','-o',str(src),str(raw)],check=True)
   r=normalize(src,root/'out')
   self.assertEqual(r['transformations'],['zstd'])
   self.assertEqual((root/'out/system.img').read_bytes(),self.payload())
 def test_xz_normalized(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'payload.xz';s.write_bytes(lzma.compress(self.payload()));r=normalize(s,root/'out')
   self.assertEqual(r['transformations'],['xz']);self.assertEqual((root/'out/system.img').read_bytes(),self.payload())
 def test_configurable_limit(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'input';s.write_bytes(b'a'*32);r=normalize(s,root/'out',64)
   self.assertEqual(r['size_limit_bytes'],64)
   with self.assertRaises(ValueError):normalize(s,root/'second',16)
 def test_input_inside_output_tree_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);out=root/'out';out.mkdir();s=out/'source';s.write_bytes(b'abc')
   with self.assertRaises(ValueError):normalize(s,out)
 def test_sparse_declared_size_limit(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'sparse';h=bytearray(28);h[:4]=bytes.fromhex('3aff26ed');h[12:16]=(4096).to_bytes(4,'little');h[16:20]=(10).to_bytes(4,'little');p.write_bytes(h)
   with self.assertRaises(ValueError):sparse_size(p,100)
 
 def test_7z_stream_selection_mocked(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'archive.7z';src.write_bytes(bytes.fromhex('377abcaf271c')+bytes(20))
   listing='Type = 7z\n\nPath = archive.7z\n\nPath = system.img\nSize = 3\nFolder = -\n\n'
   proc=type('Proc',(),{'stdout':io.BytesIO(b'abc'),'wait':lambda self:0,'kill':lambda self:None})()
   with patch('tools.gsi_extract.zipfile.is_zipfile',return_value=False),patch('tools.gsi_extract.tarfile.is_tarfile',return_value=False),patch('tools.gsi_extract.shutil.which',return_value='/fake/7z'),patch('tools.gsi_extract.subprocess.run',return_value=type('R',(),{'returncode':0,'stdout':listing})()),patch('tools.gsi_extract.subprocess.Popen',return_value=proc):
    r=normalize(src,root/'out',100)
   self.assertEqual(r['selected_member'],'system.img')
   self.assertEqual((root/'out/system.img').read_bytes(),b'abc')

 def test_exact_member_selects_from_ambiguous_archive(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'ambiguous.zip'
   with zipfile.ZipFile(s,'w') as z:
    z.writestr('system/system.img',b'first')
    z.writestr('gsi/system.img',self.payload())
   with self.assertRaises(ValueError):normalize(s,root/'ambiguous')
   r=normalize(s,root/'selected',member='gsi/system.img')
   self.assertEqual(r['selected_member'],'gsi/system.img')
   self.assertEqual((root/'selected/system.img').read_bytes(),self.payload())

 def test_output_directory_symlink_rejected_without_touching_target(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'input';src.write_bytes(b'opaque')
   target=root/'target';target.mkdir();(target/'keep').write_text('safe')
   link=root/'out-link';link.symlink_to(target,target_is_directory=True)
   with self.assertRaisesRegex(ValueError,'must not be a symlink'):normalize(src,link)
   self.assertEqual((target/'keep').read_text(),'safe')
 def test_existing_output_artifact_is_never_overwritten(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'input';src.write_bytes(b'opaque')
   out=root/'out';out.mkdir();(out/'system.img').write_bytes(b'keep')
   with self.assertRaisesRegex(ValueError,'already exist'):normalize(src,out)
   self.assertEqual((out/'system.img').read_bytes(),b'keep')
 def test_sparse_output_size_must_match_declared_geometry(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'sparse.img';header=bytearray(28)
   header[:4]=bytes.fromhex('3aff26ed');header[4:6]=(1).to_bytes(2,'little')
   header[8:10]=(28).to_bytes(2,'little');header[10:12]=(12).to_bytes(2,'little')
   header[12:16]=(4096).to_bytes(4,'little');header[16:20]=(1).to_bytes(4,'little')
   header[20:24]=(1).to_bytes(4,'little')
   chunk=(0xCAC1).to_bytes(2,'little')+b'\x00\x00'+(1).to_bytes(4,'little')+(12+4096).to_bytes(4,'little')
   src.write_bytes(header+chunk+b'\x00'*4096)
   def fake_run(command,**kwargs):
    pathlib.Path(command[-1]).write_bytes(b'X'*4095)
    return type('R',(),{'returncode':0})()
   with patch('tools.gsi_extract.shutil.which',side_effect=lambda name:'/fake/simg2img' if name=='simg2img' else None),patch('tools.gsi_extract.subprocess.run',side_effect=fake_run):
    with self.assertRaisesRegex(ValueError,'does not match sparse header geometry'):
     normalize(src,root/'out',8192)
   self.assertFalse((root/'out'/'system.img').exists())

 def test_exact_member_cannot_select_vendor_or_boot_image(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'archive.zip'
   with zipfile.ZipFile(s,'w') as z:
    z.writestr('system/system.img',self.payload())
    z.writestr('vendor/vendor.img',b'vendor')
   with self.assertRaisesRegex(ValueError,'not a recognized system image'):
    normalize(s,root/'out',member='vendor/vendor.img')

 def test_duplicate_zip_member_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'dup.zip'
   with zipfile.ZipFile(s,'w') as z:z.writestr('system.img',b'a');z.writestr('system.img',b'b')
   with self.assertRaises(ValueError):normalize(s,root/'out')

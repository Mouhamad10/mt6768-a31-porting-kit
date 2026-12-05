import bz2, gzip, pathlib, tempfile, zipfile, unittest, lzma, io, hashlib, tarfile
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
   self.assertEqual(hashlib.sha256(z.read_bytes()).hexdigest(),r['source_sha256'])
   self.assertEqual(hashlib.sha256(self.payload()).hexdigest(),r['output_sha256'])
 def test_unknown_raw_preserved(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'input';s.write_bytes(b'opaque');r=normalize(s,root/'out')
   self.assertEqual(r['filesystem_hint'],'unknown');self.assertEqual((root/'out/system.img').read_bytes(),s.read_bytes())
 def test_gzip_normalized(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'payload.gz';s.write_bytes(gzip.compress(self.payload()));r=normalize(s,root/'out')
   self.assertEqual(r['transformations'],['gzip']);self.assertEqual((root/'out/system.img').read_bytes(),self.payload())
   self.assertEqual(hashlib.sha256(s.read_bytes()).hexdigest(),r['source_sha256'])
   self.assertEqual(hashlib.sha256(self.payload()).hexdigest(),r['output_sha256'])
 def test_source_checksum_is_over_original_archive_not_selected_member(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'gsi.zip';payload=self.payload()
   with zipfile.ZipFile(s,'w') as z:z.writestr('system.img',payload);z.writestr('metadata.txt','release metadata')
   r=normalize(s,root/'out')
   self.assertEqual(hashlib.sha256(s.read_bytes()).hexdigest(),r['source_sha256'])
   self.assertNotEqual(r['source_sha256'],hashlib.sha256(payload).hexdigest())

 def test_lz4_normalized_with_bounded_stream(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'payload.lz4';s.write_bytes(bytes.fromhex('04224d18')+b'compressed')
   def fake_run(cmd,dst,limit):pathlib.Path(dst).write_bytes(self.payload())
   with patch('tools.gsi_extract.shutil.which',side_effect=lambda name:'/fake/lz4' if name=='lz4' else None),patch('tools.gsi_extract.run_bounded',side_effect=fake_run):
    r=normalize(s,root/'out')
   self.assertEqual(r['transformations'],['lz4'])
   self.assertEqual((root/'out/system.img').read_bytes(),self.payload())
 def test_zstd_normalized_with_bounded_stream(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'payload.zst';s.write_bytes(bytes.fromhex('28b52ffd')+b'compressed')
   def fake_run(cmd,dst,limit):
    pathlib.Path(dst).write_bytes(self.payload())
   with patch('tools.gsi_extract.shutil.which',side_effect=lambda name:'/fake/zstd' if name=='zstd' else None),patch('tools.gsi_extract.run_bounded',side_effect=fake_run):
    r=normalize(s,root/'out')
   self.assertEqual(r['transformations'],['zstd'])
   self.assertEqual((root/'out/system.img').read_bytes(),self.payload())
 def test_bzip2_normalized(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'payload.bz2';s.write_bytes(bz2.compress(self.payload()));r=normalize(s,root/'out')
   self.assertEqual(r['transformations'],['bzip2']);self.assertEqual((root/'out/system.img').read_bytes(),self.payload())
 def test_compressed_tar_archive_is_unpacked_in_two_stages(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);tarpath=root/'inner.tar'
   with tarfile.open(tarpath,'w') as t:
    payload=self.payload();info=tarfile.TarInfo('odd-name.bin');info.size=len(payload);t.addfile(info,io.BytesIO(payload))
   s=root/'inner.tar.gz';s.write_bytes(gzip.compress(tarpath.read_bytes()));r=normalize(s,root/'out')
   self.assertEqual(r['selected_member'],'odd-name.bin')
   self.assertEqual(r['transformations'],['gzip','nested_archive_member'])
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
   root=pathlib.Path(d);src=root/'archive.7z';src.write_bytes(bytes.fromhex('377abcaf271c')+b'fake')
   listing='Type = 7z\n\nPath = archive.7z\n\nPath = system.img\nSize = 3\nFolder = -\n\n'
   proc=type('Proc',(),{'stdout':io.BytesIO(b'abc'),'wait':lambda self:0,'kill':lambda self:None})()
   with patch('tools.gsi_extract.zipfile.is_zipfile',return_value=False),patch('tools.gsi_extract.tarfile.is_tarfile',return_value=False),patch('tools.gsi_extract.shutil.which',return_value='/fake/7z'),patch('tools.gsi_extract.subprocess.run',return_value=type('R',(),{'returncode':0,'stdout':listing})()),patch('tools.gsi_extract.subprocess.Popen',return_value=proc):
    r=normalize(src,root/'out',100)
   self.assertEqual(r['selected_member'],'system.img')
   self.assertEqual((root/'out/system.img').read_bytes(),b'abc')

 def test_archive_accepts_noncanonical_payload_name(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'vendor-name.zip';payload=self.payload()
   with zipfile.ZipFile(s,'w') as z:z.writestr('release-notes.txt',b'notes');z.writestr('payload.bin',payload)
   r=normalize(s,root/'out')
   self.assertEqual(r['selected_member'],'payload.bin')
   self.assertEqual((root/'out/system.img').read_bytes(),payload)
 def test_tar_archive_generic_member_fallback(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'vendor.tar';payload=self.payload()
   with tarfile.open(s,'w') as t:
    info=tarfile.TarInfo('image-data.bin');info.size=len(payload);t.addfile(info,io.BytesIO(payload))
   r=normalize(s,root/'out')
   self.assertEqual(r['selected_member'],'image-data.bin')
   self.assertEqual((root/'out/system.img').read_bytes(),payload)
 def test_legacy_v7_tar_is_recognized(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'legacy-v7.tar';payload=self.payload()
   # Build a minimal pre-ustar V7 header (no magic/version fields).
   header=bytearray(512)
   header[0:16]=b'legacy-system.bin'
   header[100:108]=b'0000644\\0'
   header[108:116]=b'0000000\\0'
   header[116:124]=b'0000000\\0'
   header[124:136]=f'{len(payload):011o}\\0'.encode()
   header[136:148]=b'00000000000\\0'
   header[148:156]=b'        '
   header[156:157]=b'0'
   checksum=sum(header)
   header[148:156]=f'{checksum:06o}\\0 '.encode()
   s.write_bytes(bytes(header)+payload+b'\\0'*(512-len(payload)%512 if len(payload)%512 else 0)+b'\\0'*1024)
   r=normalize(s,root/'out')
   self.assertEqual(r['selected_member'],'legacy-system.bin')
   self.assertEqual((root/'out/system.img').read_bytes(),payload)
 def test_multiple_canonical_image_paths_are_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'ambiguous.zip'
   with zipfile.ZipFile(s,'w') as z:
    z.writestr('first/system.img',self.payload())
    z.writestr('second/system.img',self.payload())
   with self.assertRaisesRegex(ValueError,'multiple canonical'):
    normalize(s,root/'out')
 def test_f2fs_and_unknown_filesystems_are_preserved(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);f2fs=bytearray(4096);f2fs[1024:1028]=bytes.fromhex('1020f5f2')
   s=root/'f2fs.img';s.write_bytes(f2fs);r=normalize(s,root/'f2fs-out')
   self.assertEqual(r['filesystem_hint'],'f2fs')
   self.assertEqual((root/'f2fs-out/system.img').read_bytes(),bytes(f2fs))
   raw=root/'future.img';raw.write_bytes(b'future-format')
   r2=normalize(raw,root/'future-out')
   self.assertEqual(r2['filesystem_hint'],'unknown')
   self.assertEqual((root/'future-out/system.img').read_bytes(),b'future-format')
 def test_duplicate_zip_member_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);s=root/'dup.zip'
   with zipfile.ZipFile(s,'w') as z:z.writestr('system.img',b'a');z.writestr('system.img',b'b')
   with self.assertRaises(ValueError):normalize(s,root/'out')

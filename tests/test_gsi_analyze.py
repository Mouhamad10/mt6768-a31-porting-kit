import pathlib, tempfile, unittest, struct
from unittest.mock import patch
from tools.gsi_analyze import archive_listing, detect

class AnalyzerTests(unittest.TestCase):
 def test_sparse_magic(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'s';p.write_bytes(bytes.fromhex('3aff26ed')+bytes(100));self.assertEqual(detect(p),'android_sparse')
 def test_erofs_magic(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'e';b=bytearray(2048);b[1024:1028]=bytes.fromhex('e2e1f5e0');p.write_bytes(b);self.assertEqual(detect(p),'erofs')
 def test_f2fs_magic(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'f';b=bytearray(2048);b[1024:1028]=bytes.fromhex('1020f5f2');p.write_bytes(b);self.assertEqual(detect(p),'f2fs')
 def test_ext4(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'x';b=bytearray(4096);b[1080:1082]=bytes.fromhex('53ef');p.write_bytes(b);self.assertEqual(detect(p),'ext4')
 def test_sparse_super_geometry_magic(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'super-sparse.img';header=bytearray(28);header[:4]=bytes.fromhex('3aff26ed')
   struct.pack_into('<H',header,4,1);struct.pack_into('<H',header,8,28);struct.pack_into('<H',header,10,12)
   struct.pack_into('<I',header,12,4096);struct.pack_into('<I',header,16,3);struct.pack_into('<I',header,20,1)
   payload=bytearray(3*4096);payload[4096:4100]=bytes.fromhex('67446c61')
   chunk=struct.pack('<HHII',0xCAC1,0,3,12+len(payload));p.write_bytes(header+chunk+payload)
   self.assertEqual(detect(p),'android_sparse_super')
 def test_raw_super_geometry_magic(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'super.img';b=bytearray(8192);b[4096:4100]=bytes.fromhex('67446c61');p.write_bytes(b);self.assertEqual(detect(p),'android_super')
 def test_zstd_magic(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'system.img.zst';p.write_bytes(bytes.fromhex('28b52ffd')+bytes(32));self.assertEqual(detect(p),'zstd')
 def test_raw_super_backup_geometry_magic(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'super-backup.img';b=bytearray(8196);b[8192:8196]=bytes.fromhex('67446c61');p.write_bytes(b);self.assertEqual(detect(p),'android_super')
 def test_7z_magic(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'archive.7z';p.write_bytes(bytes.fromhex('377abcaf271c')+bytes(20));self.assertEqual(detect(p),'7z')
 def test_7z_listing(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'archive.7z';p.write_bytes(bytes.fromhex('377abcaf271c')+bytes(20))
   output='\n'.join(['Type = 7z','','Path = archive.7z','','Path = system.img','Size = 123','Folder = -','','Path = vendor.img','Size = 456','Folder = -',''])
   with patch('tools.gsi_analyze.shutil_7z',return_value=True), patch('tools.gsi_analyze.subprocess.run',return_value=type('R',(),{'stdout':output})()):
    self.assertEqual(archive_listing(p),[{'name':'system.img','size':123},{'name':'vendor.img','size':456}])

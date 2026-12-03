import gzip,lzma,pathlib,tempfile,unittest,zipfile,shutil,subprocess
from tools.gsi_prepare import normalize,fs_type,select_image
class PrepareTests(unittest.TestCase):
 def test_archive_requires_system_img(self):
  with self.assertRaises(ValueError):select_image(['boot.img','vendor.img'])
 def test_select_image(self):
  self.assertEqual(select_image(['vendor.img','nested/system.img']), 'nested/system.img')
 def test_select_additional_system_member_names(self):
  self.assertEqual(select_image(['vendor.img','nested/system.raw']),'nested/system.raw')
  self.assertEqual(select_image(['system.erofs','boot.img']),'system.erofs')
  self.assertEqual(select_image(['system.ext4','vendor.img']),'system.ext4')
  self.assertEqual(select_image(['system.img.zst','vendor.img']),'system.img.zst')

 def test_detect_ext4(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'img';b=bytearray(1200);b[1080:1082]=bytes.fromhex('53ef');p.write_bytes(b)
   self.assertEqual(fs_type(p),'ext4')
 def test_zip_extract_candidate_and_detect(self):
  with tempfile.TemporaryDirectory() as d:
   src=pathlib.Path(d)/'a.zip';dst=pathlib.Path(d)/'out.img';b=bytearray(1200);b[1080:1082]=bytes.fromhex('53ef')
   with zipfile.ZipFile(src,'w') as z:z.writestr('system.img',b);z.writestr('notes.txt','x')
   self.assertEqual(normalize(src,dst),'ext4');self.assertEqual(fs_type(dst),'ext4')
 def test_fail_unknown_no_fallback(self):
  with tempfile.TemporaryDirectory() as d:
   src=pathlib.Path(d)/'unknown';dst=pathlib.Path(d)/'out';src.write_bytes(b'junk')
   with self.assertRaises(ValueError):normalize(src,dst)

 def test_gzip_and_xz_wrapped_system_images(self):
  image=bytearray(1200);image[1080:1082]=bytes.fromhex('53ef')
  for label,wrapped in (('gzip',gzip.compress(bytes(image))),('xz',lzma.compress(bytes(image)))):
   with self.subTest(wrapper=label),tempfile.TemporaryDirectory() as d:
    src=pathlib.Path(d)/'wrapped.img';dst=pathlib.Path(d)/'system.img'
    src.write_bytes(wrapped)
    self.assertEqual(normalize(src,dst),'ext4')
    self.assertEqual(dst.read_bytes(),bytes(image))

 def test_zstd_wrapped_system_image(self):
  if not shutil.which('zstd'):self.skipTest('zstd CLI unavailable')
  image=bytearray(1200);image[1080:1082]=bytes.fromhex('53ef')
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);raw=root/'system.img';src=root/'system.img.zst';dst=root/'out.img'
   raw.write_bytes(bytes(image))
   subprocess.run(['zstd','-q','-f','-o',str(src),str(raw)],check=True)
   self.assertEqual(normalize(src,dst),'ext4')
   self.assertEqual(dst.read_bytes(),bytes(image))

 def test_sparse_declared_expansion_limit_is_checked_before_conversion(self):
  with tempfile.TemporaryDirectory() as d:
   src=pathlib.Path(d)/'system.img';dst=pathlib.Path(d)/'out.img'
   header=bytearray(28);header[:4]=bytes.fromhex('3aff26ed')
   header[12:16]=(4096).to_bytes(4,'little');header[16:20]=(10).to_bytes(4,'little')
   src.write_bytes(header)
   with self.assertRaisesRegex(ValueError,'declared expanded size'):
    normalize(src,dst,1024)
   self.assertFalse(dst.exists())

 def test_failed_normalization_preserves_existing_output_and_cleans_temp(self):
  with tempfile.TemporaryDirectory() as d:
   src=pathlib.Path(d)/'unknown';dst=pathlib.Path(d)/'system.img'
   src.write_bytes(b'unknown');dst.write_bytes(b'previous-good-output')
   with self.assertRaises(ValueError):normalize(src,dst)
   self.assertEqual(dst.read_bytes(),b'previous-good-output')
   self.assertEqual(list(pathlib.Path(d).glob('.gsi-normalize-*')),[])


 def test_symlink_destination_is_rejected_without_touching_target(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'unknown';target=root/'protected.img';dst=root/'out.img'
   src.write_bytes(b'unknown');target.write_bytes(b'keep-me');dst.symlink_to(target)
   with self.assertRaisesRegex(ValueError,'must not be a symlink'):normalize(src,dst)
   self.assertEqual(target.read_bytes(),b'keep-me')

if __name__=='__main__':unittest.main()

import pathlib,tempfile,zipfile,unittest,tarfile,io
from unittest.mock import patch
from tools.gsi_archive_inventory import inventory
class InventoryTests(unittest.TestCase):
 def test_zip_images_only_no_extraction(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'a.zip'
   with zipfile.ZipFile(p,'w') as z:z.writestr('system.img',b'x');z.writestr('text.txt',b'y')
   r=inventory(p);self.assertEqual([x['name'] for x in r['image_candidates']],['system.img'])

 def test_zstd_member_is_listed(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'a.zip'
   with zipfile.ZipFile(p,'w') as z:z.writestr('gsi/system.img.zst',b'zstd')
   r=inventory(p);self.assertEqual(r['image_candidates'][0]['name'],'gsi/system.img.zst')

 def test_tar_member_is_listed(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'a.tar'
   with tarfile.open(p,'w') as archive:
    data=b'img';info=tarfile.TarInfo('images/system.img');info.size=len(data);archive.addfile(info,io.BytesIO(data))
   r=inventory(p);self.assertEqual(r['image_candidates'][0]['name'],'images/system.img')

 def test_7z_inventory_uses_listing_without_extracting(self):
  listing='Path = archive.7z\nType = 7z\n\n----------\nPath = system/system.img.zst\nSize = 123\nAttributes = A\n\n----------\nPath = notes.txt\nSize = 4\nAttributes = A\n'
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'a.7z';p.write_bytes(bytes.fromhex('377abcaf271c')+bytes(20))
   with patch('tools.gsi_archive_inventory.shutil.which',return_value='/fake/7z'), patch('tools.gsi_archive_inventory.subprocess.run',return_value=type('R',(),{'returncode':0,'stdout':listing,'stderr':''})()):
    r=inventory(p)
   self.assertEqual(r['image_candidates'],[{'name':'system/system.img.zst','size':123,'kind':'7z'}])

 def test_vendor_image_does_not_make_system_selection_ambiguous(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'rom.zip'
   with zipfile.ZipFile(p,'w') as z:
    z.writestr('system.img',b'system');z.writestr('vendor.img',b'vendor')
   r=inventory(p)
   self.assertEqual(len(r['image_candidates']),2)
   self.assertEqual([x['name'] for x in r['system_candidates']],['system.img'])
   self.assertFalse(r['selection_required'])

 def test_multiple_system_images_require_explicit_selection(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'ambiguous.zip'
   with zipfile.ZipFile(p,'w') as z:
    z.writestr('a/system.img',b'a');z.writestr('b/system.img',b'b')
   r=inventory(p)
   self.assertEqual(len(r['system_candidates']),2)
   self.assertTrue(r['selection_required'])

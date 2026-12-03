import pathlib,subprocess,tempfile,unittest,sys
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from tools.system_image_extract import detect, extract_erofs, extract_ext4
ROOT=pathlib.Path(__file__).resolve().parents[1];TOOL=ROOT/'tools/system_image_extract.py'
class ExtractGuard(unittest.TestCase):
 def test_detect_reads_only_magic_offsets(self):
  with tempfile.TemporaryDirectory() as td:
   img=pathlib.Path(td)/'large-sparse.img'
   with img.open('wb') as stream:
    stream.truncate(2*1024*1024*1024)
    stream.seek(1080);stream.write(bytes.fromhex('53ef'))
   with patch.object(pathlib.Path,'read_bytes',side_effect=AssertionError('whole image read')):
    self.assertEqual(detect(img),'ext4')

 def test_erofs_extraction_uses_read_only_mount_copy_and_unmount(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);image=root/'system.erofs';image.write_bytes(b'fake')
   destination=root/'tree';destination.mkdir()
   calls=[]
   def fake_run(command,**kwargs):
    calls.append(command)
    return type('Result',(),{'returncode':0,'stdout':'','stderr':''})()
   with patch('tools.system_image_extract.os.geteuid',return_value=0), \
        patch('tools.system_image_extract.shutil.which',side_effect=lambda name:'/fake/'+name), \
        patch('tools.system_image_extract.subprocess.run',side_effect=fake_run), \
        patch('tools.system_image_extract.copy_root_metadata') as copy_root:
    extract_erofs(image,destination)
   self.assertIn('mount',calls[0][0])
   self.assertEqual(calls[0][1:5],['-t','erofs','-o','loop,ro'])
   self.assertIn('cp',calls[1][0])
   self.assertIn('umount',calls[2][0])
   copy_root.assert_called_once()


 def test_ext4_extraction_uses_read_only_no_journal_mount(self):
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td);image=root/'system.ext4';image.write_bytes(b'fake')
   destination=root/'tree';destination.mkdir()
   calls=[]
   def fake_run(command,**kwargs):
    calls.append(command)
    return type('Result',(),{'returncode':0,'stdout':'','stderr':''})()
   with patch('tools.system_image_extract.os.geteuid',return_value=0), \
        patch('tools.system_image_extract.shutil.which',side_effect=lambda name:'/fake/'+name), \
        patch('tools.system_image_extract.subprocess.run',side_effect=fake_run), \
        patch('tools.system_image_extract.copy_root_metadata') as copy_root:
    extract_ext4(image,destination)
   self.assertIn('mount',calls[0][0])
   self.assertEqual(calls[0][1:5],['-t','ext4','-o','loop,ro,noload'])
   self.assertIn('cp',calls[1][0])
   self.assertIn('umount',calls[2][0])
   copy_root.assert_called_once()

 def test_unknown_image_refused(self):
  with tempfile.TemporaryDirectory() as td:
   img=pathlib.Path(td)/'unknown.img';img.write_bytes(b'not filesystem')
   dst=pathlib.Path(td)/'tree'
   r=subprocess.run(['python3',str(TOOL),str(img),str(dst)],capture_output=True,text=True)
   self.assertNotEqual(r.returncode,0);self.assertIn('unknown filesystem',r.stderr)
 def test_nonempty_destination_refused(self):
  with tempfile.TemporaryDirectory() as td:
   img=pathlib.Path(td)/'img';img.write_bytes(b'x'*4096)
   dst=pathlib.Path(td)/'tree';dst.mkdir();(dst/'keep').write_text('x')
   r=subprocess.run(['python3',str(TOOL),str(img),str(dst)],capture_output=True,text=True)
   self.assertNotEqual(r.returncode,0);self.assertIn('destination must be absent or empty',r.stderr)
if __name__=='__main__':unittest.main()

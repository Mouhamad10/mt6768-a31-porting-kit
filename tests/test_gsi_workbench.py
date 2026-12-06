import pathlib, tempfile, unittest, struct
from tools.gsi_workbench import analyze, detect

class WorkbenchTests(unittest.TestCase):
    def test_unknown_small_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"x.bin"; p.write_bytes(b"not an image")
            self.assertEqual(analyze(p)["type"],"unknown")
    def test_ext4_signature(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"fake.img"; b=bytearray(1200); b[1080:1082]=bytes.fromhex("53ef"); p.write_bytes(b)
            self.assertEqual(detect(p),"ext4")
    def test_sparse_dynamic_super_geometry_magic(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"super-sparse.img"
            header=bytearray(28);header[:4]=bytes.fromhex("3aff26ed")
            struct.pack_into("<H",header,4,1);struct.pack_into("<H",header,8,28)
            struct.pack_into("<H",header,10,12);struct.pack_into("<I",header,12,4096)
            struct.pack_into("<I",header,16,3);struct.pack_into("<I",header,20,1)
            payload=bytearray(3*4096);payload[4096:4100]=bytes.fromhex("67446c61")
            chunk=struct.pack("<HHII",0xCAC1,0,3,12+len(payload))
            p.write_bytes(header+chunk+payload)
            self.assertEqual(detect(p),"android_sparse_super")
            self.assertEqual(analyze(p)["type"],"android_sparse_super")

    def test_raw_dynamic_super_geometry_magic(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"super.img"; b=bytearray(8192)
            b[4096:4100]=bytes.fromhex("67446c61"); p.write_bytes(b)
            self.assertEqual(detect(p),"android_super")
            self.assertEqual(analyze(p)["type"],"android_super")
    def test_raw_super_backup_geometry_detected(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"super-backup.img"; b=bytearray(12288)
            b[8192:8196]=bytes.fromhex("67446c61"); p.write_bytes(b)
            self.assertEqual(detect(p),"android_super")

    def test_empty_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"empty"; p.touch()
            with self.assertRaises(ValueError): analyze(p)
    def test_zip_inventory_and_candidate(self):
        import zipfile
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"gsi.zip"
            with zipfile.ZipFile(p,"w") as z: z.writestr("system.img",b"fake"); z.writestr("readme.txt",b"x")
            r=analyze(p); self.assertEqual(r["type"],"zip")
            self.assertEqual(r["system_image_candidates"][0]["name"],"system.img")

if __name__=="__main__": unittest.main()

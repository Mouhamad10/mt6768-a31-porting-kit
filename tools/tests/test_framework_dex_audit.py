import hashlib, pathlib, struct, tempfile, unittest, zipfile, zlib, subprocess, sys

TOOL = pathlib.Path(__file__).resolve().parents[1] / "framework_dex_audit.py"

def make_dex(version="039", container_tail=0):
    header_size = 0x78 if version == "041" else 0x70
    data = bytearray(header_size + container_tail)
    data[:8] = f"dex\n{version}\0".encode("ascii")
    struct.pack_into("<III", data, 32, header_size, header_size, 0x12345678)
    if version == "041": struct.pack_into("<II", data, 0x70, len(data), 0)
    data[12:32] = hashlib.sha1(data[32:header_size]).digest()
    struct.pack_into("<I", data, 8, zlib.adler32(data[12:header_size]) & 0xffffffff)
    return bytes(data)

class FrameworkDexAuditTests(unittest.TestCase):
    def run_audit(self, root, output):
        return subprocess.run([sys.executable, str(TOOL), str(root), "--output", str(output)],
                              text=True, capture_output=True)

    def test_valid_standalone_and_multidex_archive(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td); (root/"system/framework").mkdir(parents=True)
            dex = make_dex()
            (root/"system/framework/classes.dex").write_bytes(dex)
            with zipfile.ZipFile(root/"system/framework/framework.jar", "w") as z:
                z.writestr("classes.dex", dex); z.writestr("classes2.dex", dex)
            (root/"system/etc").mkdir()
            (root/"system/etc/boot-image.prof").write_text("/system/framework/framework.jar\n")
            out = pathlib.Path(td)/"report.json"
            proc = self.run_audit(root, out)
            self.assertEqual(0, proc.returncode, proc.stderr)
            import json
            report = json.loads(out.read_text())
            self.assertEqual(3, report["summary"]["dex_entry_count"])
            self.assertEqual(0, report["summary"]["invalid_dex_count"])
            self.assertIn("/system/framework/framework.jar", report["bootclasspath_references"])


    def test_dex_041_extended_header_is_valid(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            (root/"system/classes.dex").write_bytes(make_dex("041"))
            out=pathlib.Path(td)/"report.json"; proc=self.run_audit(root,out)
            self.assertEqual(0,proc.returncode,proc.stdout+proc.stderr)
            import json
            item=json.loads(out.read_text())["dex_files"][0]
            self.assertEqual(0x78,item["expected_header_size"])
            self.assertEqual("valid",item["status"])


    def test_dex_041_container_size_can_exceed_first_dex_file_size(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); (root/"system").mkdir()
            (root/"system/classes.dex").write_bytes(make_dex("041", container_tail=64))
            out=pathlib.Path(td)/"report.json"; proc=self.run_audit(root,out)
            self.assertEqual(0,proc.returncode,proc.stdout+proc.stderr)
            import json
            item=json.loads(out.read_text())["dex_files"][0]
            self.assertEqual(0x78+64,item["container_size"])
            self.assertEqual(0x78,item["file_size"])
            self.assertEqual("valid",item["status"])

    def test_corrupt_dex_is_reported_and_returns_failure(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td); (root/"system").mkdir()
            bad = bytearray(make_dex()); bad[8] ^= 0xff
            (root/"system/classes.dex").write_bytes(bad)
            out = pathlib.Path(td)/"report.json"
            proc = self.run_audit(root, out)
            self.assertEqual(1, proc.returncode)
            import json
            report = json.loads(out.read_text())
            self.assertEqual(1, report["summary"]["invalid_dex_count"])
            self.assertFalse(report["dex_files"][0]["checksum_ok"])

    def test_read_only_and_art_magic_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td); (root/"system/framework/oat/arm64").mkdir(parents=True)
            artifact = root/"system/framework/oat/arm64/boot.oat"
            artifact.write_bytes(b"oat\n" + b"test")
            before = artifact.read_bytes()
            out = pathlib.Path(td)/"report.json"
            proc = self.run_audit(root, out)
            self.assertEqual(0, proc.returncode, proc.stderr)
            self.assertEqual(before, artifact.read_bytes())

if __name__ == "__main__":
    unittest.main()

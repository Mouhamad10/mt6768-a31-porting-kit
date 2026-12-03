import json
import os
import pathlib
import tempfile
import unittest
import zipfile

from tools.gsi_payload_extract import (
    choose_system_partitions,
    extract,
    is_payload_source,
    parse_partition_list,
)


class PayloadExtractTests(unittest.TestCase):
    def test_detects_raw_payload_magic(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "payload.bin"
            path.write_bytes(b"CrAU" + b"\0" * 32)
            self.assertTrue(is_payload_source(path))

    def test_detects_ota_zip_with_payload_bin(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "ota.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("payload.bin", b"CrAU" + b"\0" * 32)
                archive.writestr("payload_properties.txt", "FILE_HASH=abc")
            self.assertTrue(is_payload_source(path))

    def test_prefers_direct_system_image_when_zip_has_both(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "mixed.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("payload.bin", b"CrAU")
                archive.writestr("images/system.img", b"not-a-real-image")
            self.assertFalse(is_payload_source(path))

    def test_machine_partition_list_parser(self):
        self.assertEqual(
            {"system": 1024 * 1024, "system_ext": 512 * 1024},
            parse_partition_list("system:1024\nsystem_ext:512\n")
        )

    def test_selects_system_and_matching_system_ext(self):
        selected = choose_system_partitions(
            {"system_a": 1024, "system_b": 1024, "system_ext_a": 512, "vendor_a": 256},
            "a",
        )
        self.assertEqual(["system_a", "system_ext_a"], selected)

    def test_auto_slot_rejects_ambiguous_ab_payload(self):
        with self.assertRaises(ValueError):
            choose_system_partitions({"system_a": 100, "system_b": 100}, "auto")

    def test_auto_slot_accepts_single_system_slot(self):
        self.assertEqual(["system_b"], choose_system_partitions({"system_b": 100}, "auto"))

    def test_extract_uses_verified_selected_partition_list(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            source = root / "ota.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("payload.bin", b"CrAU" + b"\0" * 32)
            fake = root / "payload-dumper-go"
            fake.write_text("""#!/usr/bin/env python3
import pathlib,sys
args=sys.argv[1:]
if "-l" in args:
 print("system:1024")
 print("system_ext:512")
 raise SystemExit(0)
out=pathlib.Path(args[args.index("-o")+1]);out.mkdir(exist_ok=True)
parts=args[args.index("-p")+1].split(",")
for part in parts:(out/(part+".img")).write_bytes((part+"-image").encode())
""")
            fake.chmod(0o755)
            output = root / "out"
            report = extract(source, output, str(fake), "auto", 2 * 1024 * 1024)
            self.assertEqual(["system", "system_ext"], report["selected_partitions"])
            self.assertTrue(report["system_ext_merge_required"])
            self.assertEqual("not_implemented_requires_review", report["system_ext_merge_status"])
            self.assertTrue((output / "system.img").is_file())
            self.assertTrue((output / "system_ext.img").is_file())
            disk = json.loads((output / "payload-report.json").read_text())
            self.assertEqual(report["source_sha256"], disk["source_sha256"])

    def test_actual_combined_output_limit_is_enforced_after_extraction(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            source = root / "ota.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("payload.bin", b"CrAU")
            fake = root / "payload-dumper-go"
            fake.write_text("""#!/usr/bin/env python3
import pathlib,sys
args=sys.argv[1:]
if "-l" in args:
 print("system:512")
 print("system_ext:512")
 raise SystemExit(0)
out=pathlib.Path(args[args.index("-o")+1]);out.mkdir(exist_ok=True)
for part in args[args.index("-p")+1].split(","):(out/(part+".img")).write_bytes(b"x"*600000)
""")
            fake.chmod(0o755)
            with self.assertRaises(ValueError):
                extract(source, root / "out", str(fake), "auto", 1024 * 1024)

    def test_declared_output_limit_is_enforced_before_extraction(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            source = root / "ota.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("payload.bin", b"CrAU")
            fake = root / "payload-dumper-go"
            fake.write_text("#!/bin/sh\nprintf 'system:4096\\n'\n")
            fake.chmod(0o755)
            with self.assertRaises(ValueError):
                extract(source, root / "out", str(fake), "auto", 1024)


if __name__ == "__main__":
    unittest.main()

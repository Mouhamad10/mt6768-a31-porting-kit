import json
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from tools.super_image_extract import detect_super_image, extract_super, sparse_expanded_size


class SuperImageExtractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.tools = self.root / "bin"
        self.tools.mkdir()
        self.super = self.root / "super.img"
        self.super.write_bytes(b"RAW-SUPER" + b"\0" * 8192)
        self.metadata = {
            "block_devices": [{"name": "super", "size": "8192", "block_size": "4096"}],
            "partitions": [
                {"name": "system", "group_name": "main", "size": "8192", "is_dynamic": True},
                {"name": "vendor", "group_name": "main", "size": "4096", "is_dynamic": True},
                {"name": "product", "group_name": "main", "size": "4096", "is_dynamic": True},
            ],
            "groups": [{"name": "main", "maximum_size": "0", "flags": 0}]
        }
        self.env_patcher = patch.dict(os.environ, {
            "LP_FIXTURE": json.dumps(self.metadata),
            "LP_CALL_LOG": str(self.root / "calls.jsonl"),
        })
        self.env_patcher.start()
        self.lpdump = self._tool("lpdump", """#!/usr/bin/env python3
import json, os, sys
with open(os.environ['LP_CALL_LOG'], 'a') as f: f.write(json.dumps(['lpdump'] + sys.argv[1:]) + '\\n')
print(os.environ['LP_FIXTURE'])
""")
        self.lpunpack = self._tool("lpunpack", """#!/usr/bin/env python3
import json, os, pathlib, sys
args=sys.argv[1:]
with open(os.environ['LP_CALL_LOG'], 'a') as f: f.write(json.dumps(['lpunpack'] + args) + '\\n')
out=pathlib.Path(args[-1]); out.mkdir(parents=True, exist_ok=True)
meta=json.loads(os.environ['LP_FIXTURE'])
names=[x.split('=',1)[1] for x in args if x.startswith('--partition=')]
if not names: names=[x['name'] for x in meta['partitions']]
for item in meta['partitions']:
 if item['name'] in names: (out/(item['name']+'.img')).write_bytes(b'P'*int(item['size']))
""")
        self.simg2img = self._tool("simg2img", """#!/usr/bin/env python3
import pathlib, shutil, sys
shutil.copyfile(sys.argv[1],sys.argv[2])
""")

    def tearDown(self):
        self.env_patcher.stop()
        self.temp.cleanup()

    def _tool(self, name, body):
        path = self.tools / name
        path.write_text(body)
        path.chmod(0o755)
        return str(path)

    def _extract(self, dest, **kwargs):
        return extract_super(
            self.super, dest, lpdump_path=self.lpdump,
            lpunpack_path=self.lpunpack, simg2img_path=self.simg2img,
            **kwargs
        )

    def test_extracts_requested_partition_and_records_provenance(self):
        dest = self.root / "out"
        report = self._extract(dest, slot=1, partitions=["system"])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["metadata_slot"], 1)
        self.assertEqual(report["backing_block_device"]["size_bytes"], 8192)
        self.assertEqual(report["extracted_partitions"][0]["group_name"], "main")
        self.assertEqual([x["name"] for x in report["extracted_partitions"]], ["system"])
        self.assertEqual((dest / "system.img").stat().st_size, 8192)
        self.assertFalse((dest / "vendor.img").exists())
        self.assertTrue((dest / "super-extraction-report.json").is_file())
        calls = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertIn("--slot=1", calls[0])
        self.assertIn("--slot=1", calls[1])
        self.assertIn("--partition=system", calls[1])


    def test_capacity_report_includes_group_limit_and_unallocated_upper_bound(self):
        super_image = self.root / "super-capacity.img"
        super_image.write_bytes(b"R" * 32768)
        metadata = {
            "block_devices": [{"name": "super", "size": "32768", "block_size": "4096"}],
            "partitions": [
                {"name": "system", "group_name": "main", "size": "8192", "is_dynamic": True},
                {"name": "vendor", "group_name": "main", "size": "4096", "is_dynamic": True},
                {"name": "product", "group_name": "main", "size": "4096", "is_dynamic": True},
            ],
            "groups": [{"name": "main", "maximum_size": "24576", "flags": 0}],
        }
        with patch.dict(os.environ, {"LP_FIXTURE": json.dumps(metadata)}):
            report = extract_super(
                super_image, self.root / "capacity-out",
                lpdump_path=self.lpdump, lpunpack_path=self.lpunpack,
                simg2img_path=self.simg2img,
            )
        capacity = report["capacity_analysis"]
        self.assertEqual(capacity["total_allocated_partition_bytes"], 16384)
        self.assertEqual(capacity["unallocated_backing_bytes_upper_bound"], 16384)
        self.assertEqual(capacity["groups"][0]["maximum_size_bytes"], 24576)
        self.assertEqual(capacity["groups"][0]["remaining_within_group_bytes"], 8192)
        self.assertFalse(capacity["resize_permission_established"])

    def test_exact_a_b_partition_names_are_independent_of_metadata_slot(self):
        fixture = json.dumps({"block_devices": [{"name": "super", "size": "8192", "block_size": "4096"}], "partitions": [
            {"name": "system_a", "group_name": "main", "size": "8192", "is_dynamic": True},
            {"name": "system_b", "group_name": "main", "size": "8192", "is_dynamic": True},
        ]})
        with patch.dict(os.environ, {"LP_FIXTURE": fixture}):
            # The metadata copy number and the logical partition suffix are
            # separate dimensions; choosing copy 1 must not silently choose B.
            copy_one_a = self.root / "copy-one-a"
            report_a = self._extract(copy_one_a, slot=1, partitions=["system_a"])
            self.assertEqual(report_a["extracted_partitions"][0]["name"], "system_a")
            self.assertTrue((copy_one_a / "system_a.img").is_file())
            copy_zero_b = self.root / "copy-zero-b"
            report_b = self._extract(copy_zero_b, slot=0, partitions=["system_b"])
            self.assertEqual(report_b["extracted_partitions"][0]["name"], "system_b")
            self.assertTrue((copy_zero_b / "system_b.img").is_file())

    def test_metadata_slot_three_is_forwarded_without_a_b_hardcoding(self):
        dest = self.root / "slot-two"
        report = self._extract(dest, slot=2, partitions=["system"])
        self.assertEqual(report["metadata_slot"], 2)
        calls = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertIn("--slot=2", calls[0])
        self.assertIn("--slot=2", calls[1])

    def test_default_extracts_all_partitions(self):
        dest = self.root / "all"
        report = self._extract(dest)
        self.assertEqual(report["selected_partition_count"], 3)
        self.assertEqual({p.name for p in dest.glob("*.img")}, {"system.img", "vendor.img", "product.img"})

    def test_backing_device_larger_than_raw_image_is_rejected(self):
        fixture = json.dumps({
            "block_devices": [{"name": "super", "size": "16777216", "block_size": "4096"}],
            "partitions": [{"name": "system", "size": "4096", "is_dynamic": True}],
        })
        with patch.dict(os.environ, {"LP_FIXTURE": fixture}):
            with self.assertRaisesRegex(RuntimeError, "exceeds raw super image size"):
                self._extract(self.root / "truncated-super")
        calls = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertEqual([x[0] for x in calls], ["lpdump"])

    def test_multi_device_super_metadata_is_rejected_before_unpack(self):
        fixture = json.dumps({
            "block_devices": [{"name": "super", "size": "8192", "block_size": "4096"}, {"name": "super2", "size": "8192", "block_size": "4096"}],
            "partitions": [{"name": "system", "size": "4096", "is_dynamic": True}]
        })
        with patch.dict(os.environ, {"LP_FIXTURE": fixture}):
            with self.assertRaisesRegex(RuntimeError, "multi-device super layouts"):
                self._extract(self.root / "multi-device")
        calls = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertEqual([x[0] for x in calls], ["lpdump"])

    def test_missing_partition_fails_without_publishing_output(self):
        dest = self.root / "missing"
        with self.assertRaisesRegex(ValueError, "absent from selected metadata slot"):
            self._extract(dest, partitions=["system_ext"])
        self.assertFalse(dest.exists())

    def test_declared_output_limit_fails_before_lpunpack(self):
        dest = self.root / "limited"
        with self.assertRaisesRegex(ValueError, "exceed configured output byte limit"):
            self._extract(dest, partitions=["system", "vendor"], max_bytes=10000)
        self.assertFalse(dest.exists())
        calls = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertEqual([x[0] for x in calls], ["lpdump"])

    def test_unsafe_metadata_partition_name_is_rejected(self):
        fixture = json.dumps({"block_devices": [{"name": "super", "size": "8192", "block_size": "4096"}], "partitions": [
            {"name": "../system", "size": "4096"}
        ]})
        with patch.dict(os.environ, {"LP_FIXTURE": fixture}):
            with self.assertRaisesRegex(RuntimeError, "unsafe partition name"):
                self._extract(self.root / "unsafe")

    def test_static_partition_entry_is_not_extracted_as_dynamic(self):
        fixture = json.dumps({"block_devices": [{"name": "super", "size": "8192", "block_size": "4096"}], "partitions": [
            {"name": "system", "group_name": "main", "size": "4096", "is_dynamic": False}
        ]})
        with patch.dict(os.environ, {"LP_FIXTURE": fixture}):
            with self.assertRaisesRegex(RuntimeError, "not marked dynamic"):
                self._extract(self.root / "static-entry")

    def test_missing_dynamic_marker_is_rejected(self):
        fixture = json.dumps({
            "block_devices": [{"name": "super", "size": "8192", "block_size": "4096"}],
            "partitions": [{"name": "system", "group_name": "main", "size": "4096"}],
        })
        with patch.dict(os.environ, {"LP_FIXTURE": fixture}):
            with self.assertRaisesRegex(RuntimeError, "not marked dynamic"):
                self._extract(self.root / "missing-dynamic-marker")

    def test_missing_partition_group_is_rejected(self):
        fixture = json.dumps({
            "block_devices": [{"name": "super", "size": "8192", "block_size": "4096"}],
            "partitions": [{"name": "system", "size": "4096", "is_dynamic": True}],
        })
        with patch.dict(os.environ, {"LP_FIXTURE": fixture}):
            with self.assertRaisesRegex(RuntimeError, "invalid group name"):
                self._extract(self.root / "missing-group")

    def test_non_sector_aligned_metadata_size_is_rejected(self):
        fixture = json.dumps({"block_devices": [{"name": "super", "size": "8192", "block_size": "4096"}], "partitions": [
            {"name": "system", "group_name": "main", "size": "4097", "is_dynamic": True}
        ]})
        with patch.dict(os.environ, {"LP_FIXTURE": fixture}):
            with self.assertRaisesRegex(RuntimeError, "sector-aligned"):
                self._extract(self.root / "bad-size")

    def test_symlink_destination_is_rejected(self):
        target = self.root / "target"
        target.mkdir()
        link = self.root / "link"
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "must not be symlinks"):
            self._extract(link)
        self.assertEqual(list(target.iterdir()), [])

    def test_nonempty_destination_is_not_overwritten(self):
        dest = self.root / "existing"
        dest.mkdir()
        keep = dest / "keep.txt"
        keep.write_text("preserve")
        with self.assertRaisesRegex(ValueError, "empty directory"):
            self._extract(dest)
        self.assertEqual(keep.read_text(), "preserve")

    def test_lpunpack_failure_does_not_publish_partial_tree(self):
        broken = self._tool("lpunpack-fail", "#!/usr/bin/env python3\nraise SystemExit(9)\n")
        with self.assertRaisesRegex(RuntimeError, "lpunpack extraction failed"):
            extract_super(self.super, self.root / "failed", lpdump_path=self.lpdump,
                          lpunpack_path=broken)
        self.assertFalse((self.root / "failed").exists())

    def test_sparse_super_is_unsparsed_with_exact_size_check(self):
        sparse = self.root / "super-sparse.img"
        header = bytearray(28)
        header[:4] = bytes.fromhex("3aff26ed")
        struct.pack_into("<H", header, 4, 1)
        struct.pack_into("<H", header, 8, 28)
        struct.pack_into("<H", header, 10, 12)
        struct.pack_into("<I", header, 12, 4096)
        struct.pack_into("<I", header, 16, 2)
        struct.pack_into("<I", header, 20, 1)
        sparse.write_bytes(header + b"fake-chunk" + b"\\0" * (4096 - len(header) - len(b"fake-chunk")) )
        raw_fixture = self.root / "raw-fixture"
        raw_fixture.write_bytes(b"R" * 8192)
        self._tool("simg2img", "#!/usr/bin/env python3\nimport shutil,sys\nshutil.copyfile("+repr(str(raw_fixture))+",sys.argv[2])\n")
        report = extract_super(sparse, self.root / "sparse-out", lpdump_path=self.lpdump,
                               lpunpack_path=self.lpunpack, simg2img_path=self.simg2img)
        self.assertEqual(report["input"]["format"], "android_sparse")
        self.assertFalse((self.root / "sparse-out" / "super.raw.img").exists())

    def test_sparse_declared_size_is_bounded(self):
        sparse = self.root / "super-sparse.img"
        header = bytearray(28)
        header[:4] = bytes.fromhex("3aff26ed")
        struct.pack_into("<H", header, 4, 1)
        struct.pack_into("<H", header, 8, 28)
        struct.pack_into("<H", header, 10, 12)
        struct.pack_into("<I", header, 12, 4096)
        struct.pack_into("<I", header, 16, 4)
        struct.pack_into("<I", header, 20, 1)
        sparse.write_bytes(header + b"fake" + b"\\0" * (4096 - len(header) - len(b"fake")) )
        with self.assertRaisesRegex(ValueError, "expanded super image exceeds"):
            extract_super(sparse, self.root / "sparse-limited", max_bytes=8192,
                          lpdump_path=self.lpdump, lpunpack_path=self.lpunpack,
                          simg2img_path=self.simg2img)


    def test_raw_super_input_limit_is_enforced_before_metadata_tools(self):
        dest = self.root / "too-large"
        with self.assertRaisesRegex(ValueError, "input exceeds configured byte limit"):
            self._extract(dest, max_bytes=1024)
        self.assertFalse(dest.exists())
        self.assertFalse((self.root / "calls.jsonl").exists())

    def test_unexpected_lpunpack_output_is_rejected(self):
        noisy = self._tool("lpunpack-noisy", """#!/usr/bin/env python3
import pathlib, sys
args=sys.argv[1:]
out=pathlib.Path(args[-1]); out.mkdir(parents=True, exist_ok=True)
(out/"unexpected.img").write_bytes(b"x")
""")
        dest = self.root / "unexpected"
        with self.assertRaisesRegex(RuntimeError, "output set mismatch"):
            extract_super(self.super, dest, partitions=["system"],
                          lpdump_path=self.lpdump, lpunpack_path=noisy)
        self.assertFalse(dest.exists())

    def test_source_mutation_during_extraction_is_not_published(self):
        mutating = self._tool("lpunpack-mutating", """#!/usr/bin/env python3
import pathlib, sys
args=sys.argv[1:]
source=pathlib.Path(args[-2])
out=pathlib.Path(args[-1]); out.mkdir(parents=True, exist_ok=True)
(out/"system.img").write_bytes(b"P"*8192)
source.write_bytes(source.read_bytes()+b"changed")
""")
        dest = self.root / "mutated"
        with self.assertRaisesRegex(RuntimeError, "changed during extraction"):
            extract_super(self.super, dest, partitions=["system"],
                          lpdump_path=self.lpdump, lpunpack_path=mutating)
        self.assertFalse(dest.exists())


    def _write_sparse_raw_chunk(self, path, raw):
        self.assertEqual(len(raw) % 4096, 0)
        header = bytearray(28)
        header[:4] = bytes.fromhex("3aff26ed")
        struct.pack_into("<H", header, 4, 1)
        struct.pack_into("<H", header, 8, 28)
        struct.pack_into("<H", header, 10, 12)
        struct.pack_into("<I", header, 12, 4096)
        struct.pack_into("<I", header, 16, len(raw) // 4096)
        struct.pack_into("<I", header, 20, 1)
        chunk_header = struct.pack("<HHII", 0xCAC1, 0, len(raw) // 4096, 12 + len(raw))
        path.write_bytes(header + chunk_header + raw)


    def test_detect_cli_reports_dynamic_super(self):
        image = self.root / "raw-super-cli"
        data = bytearray(12288)
        data[4096:4100] = bytes.fromhex("67446c61")
        image.write_bytes(data)
        tool = pathlib.Path(__file__).resolve().parents[1] / "tools" / "super_image_extract.py"
        result = subprocess.run([sys.executable, str(tool), str(image), "--detect"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "android_dynamic_super")

    def test_raw_super_geometry_is_detected_without_lpdump(self):
        image = self.root / "raw-super"
        data = bytearray(12288)
        data[4096:4100] = bytes.fromhex("67446c61")
        image.write_bytes(data)
        self.assertTrue(detect_super_image(image))

    def test_sparse_super_geometry_is_detected_without_full_unsparse(self):
        image = self.root / "sparse-super"
        data = bytearray(12288)
        data[4096:4100] = bytes.fromhex("67446c61")
        data[8192:8196] = bytes.fromhex("67446c61")
        self._write_sparse_raw_chunk(image, data)
        self.assertTrue(detect_super_image(image))

    def test_sparse_system_image_without_lp_geometry_is_not_super(self):
        image = self.root / "sparse-system"
        self._write_sparse_raw_chunk(image, bytearray(12288))
        self.assertFalse(detect_super_image(image))

    def test_sparse_size_parser_rejects_bad_geometry(self):
        sparse = self.root / "bad.img"
        sparse.write_bytes(bytes.fromhex("3aff26ed") + b"\0" * 24)
        with self.assertRaisesRegex(ValueError, "unsupported or malformed|invalid Android sparse geometry"):
            sparse_expanded_size(sparse, 1024 * 1024)


if __name__ == "__main__":
    unittest.main()

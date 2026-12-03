import os
import pathlib
import tempfile
import unittest

from tools.tree_metadata import compare, copy_root_metadata, snapshot_to


class TreeMetadataTests(unittest.TestCase):
    def test_identical_tree_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "tree"
            root.mkdir()
            (root / "sub").mkdir()
            (root / "sub" / "file").write_text("payload\n")
            (root / "link").symlink_to("sub/file")
            manifest = pathlib.Path(td) / "source.json"
            report = pathlib.Path(td) / "compare.json"
            snapshot_to(root, manifest)
            result = compare(manifest, root, report)
            self.assertEqual("PASS", result["result"])
            self.assertTrue(report.is_file())

    def test_mode_change_is_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "tree"
            root.mkdir()
            item = root / "build.prop"
            item.write_text("ro.test=1\n")
            item.chmod(0o644)
            manifest = pathlib.Path(td) / "source.json"
            snapshot_to(root, manifest)
            item.chmod(0o600)
            result = compare(manifest, root, pathlib.Path(td) / "compare.json")
            self.assertEqual("FAIL", result["result"])
            self.assertIn("mode", result["changed"][0]["fields"])

    def test_symlink_target_change_is_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "tree"
            root.mkdir()
            (root / "link").symlink_to("first")
            manifest = pathlib.Path(td) / "source.json"
            snapshot_to(root, manifest)
            (root / "link").unlink()
            (root / "link").symlink_to("second")
            result = compare(manifest, root, pathlib.Path(td) / "compare.json")
            self.assertEqual("FAIL", result["result"])
            link_change = next(item for item in result["changed"] if item["path"] == "link")
            self.assertIn("target", link_change["fields"])

    def test_hardlink_relationship_change_is_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "tree"
            root.mkdir()
            first = root / "first"
            second = root / "second"
            first.write_text("same inode\n")
            os.link(first, second)
            manifest = pathlib.Path(td) / "source.json"
            snapshot_to(root, manifest)
            replacement = root / "replacement"
            replacement.write_text("same inode\n")
            os.replace(replacement, second)
            result = compare(manifest, root, pathlib.Path(td) / "compare.json")
            self.assertEqual("FAIL", result["result"])
            self.assertFalse(result["hardlink_groups_match"])

    def test_xattr_change_is_detected_when_supported(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "tree"
            root.mkdir()
            item = root / "file"
            item.write_text("x")
            try:
                os.setxattr(item, "user.a31_test", b"before")
            except (AttributeError, OSError):
                self.skipTest("user xattrs are unavailable on this filesystem")
            manifest = pathlib.Path(td) / "source.json"
            snapshot_to(root, manifest)
            os.setxattr(item, "user.a31_test", b"after")
            result = compare(manifest, root, pathlib.Path(td) / "compare.json")
            self.assertEqual("FAIL", result["result"])
            self.assertIn("xattrs", result["changed"][0]["fields"])

    def test_root_directory_metadata_is_included_and_checked(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "tree"
            root.mkdir()
            (root / "file").write_text("payload")
            manifest = pathlib.Path(td) / "source.json"
            snapshot_to(root, manifest)
            root.chmod(0o700)
            result = compare(manifest, root, pathlib.Path(td) / "compare.json")
            self.assertEqual("FAIL", result["result"])
            root_change = next(item for item in result["changed"] if item["path"] == ".")
            self.assertIn("mode", root_change["fields"])

    def test_copy_root_metadata_restores_mode_and_timestamp(self):
        with tempfile.TemporaryDirectory() as td:
            source = pathlib.Path(td) / "source"
            destination = pathlib.Path(td) / "destination"
            source.mkdir()
            destination.mkdir()
            source.chmod(0o711)
            os.utime(source, ns=(1_700_000_000_000_000_000, 1_700_000_001_000_000_000))
            copy_root_metadata(source, destination)
            self.assertEqual(0o711, destination.stat().st_mode & 0o777)
            self.assertEqual(source.stat().st_mtime_ns, destination.stat().st_mtime_ns)

    def test_snapshot_output_cannot_be_inside_source_tree(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "tree"
            root.mkdir()
            with self.assertRaises(ValueError):
                snapshot_to(root, root / "manifest.json")


if __name__ == "__main__":
    unittest.main()

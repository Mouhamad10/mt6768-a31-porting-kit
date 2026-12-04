import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import check_sepolicy_mapping as mapping


class MappingInspectionTests(unittest.TestCase):
    def test_directory_reports_required_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            directory = root / "etc/selinux/mapping"
            directory.mkdir(parents=True)
            (directory / "31.0.cil").write_text("# mapping")
            (directory / "README").write_text("not a mapping")
            self.assertEqual(mapping.list_mapping_dir(root), ["31.0.cil"])

    def test_directory_missing_is_a_real_empty_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(mapping.list_mapping_dir(pathlib.Path(tmp)), [])

    def test_mapping_path_file_is_error_not_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = root / "etc/selinux/mapping"
            path.parent.mkdir(parents=True)
            path.write_text("not a directory")
            with self.assertRaises(RuntimeError):
                mapping.list_mapping_dir(root)

    @mock.patch.object(mapping.shutil, "which", return_value="/usr/sbin/debugfs")
    @mock.patch.object(mapping.subprocess, "run")
    def test_ext4_missing_mapping_only_after_valid_image(self, run, _which):
        run.side_effect = [
            mock.Mock(returncode=0, stdout="Filesystem UUID: abc\n", stderr=""),
            mock.Mock(returncode=0, stdout="File not found by ext2_lookup\n", stderr=""),
        ]
        self.assertEqual(mapping.list_mapping_ext4(pathlib.Path("system.img")), [])
        self.assertEqual(run.call_count, 2)

    @mock.patch.object(mapping.shutil, "which", return_value="/usr/sbin/debugfs")
    @mock.patch.object(mapping.subprocess, "run")
    def test_ext4_invalid_image_is_inspection_error(self, run, _which):
        run.return_value = mock.Mock(returncode=0, stdout="bad filesystem\n", stderr="")
        with self.assertRaises(RuntimeError):
            mapping.list_mapping_ext4(pathlib.Path("broken.img"))

    @mock.patch.object(mapping.shutil, "which", return_value="/usr/bin/fsck.erofs")
    @mock.patch.object(mapping.subprocess, "run")
    def test_erofs_failed_extract_is_not_reported_as_missing(self, run, _which):
        run.return_value = mock.Mock(returncode=2, stdout="", stderr="corrupt image")
        with self.assertRaisesRegex(RuntimeError, "could not inspect"):
            mapping.list_mapping_erofs(pathlib.Path("broken.img"))

    @mock.patch.object(mapping.shutil, "which", return_value="/usr/bin/fsck.erofs")
    @mock.patch.object(mapping.subprocess, "run")
    def test_erofs_success_without_mapping_directory_is_missing(self, run, _which):
        run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
        self.assertEqual(mapping.list_mapping_erofs(pathlib.Path("system.img")), [])

    @mock.patch.object(mapping.shutil, "which", return_value="/usr/sbin/debugfs")
    @mock.patch.object(mapping.subprocess, "run")
    def test_ext4_existing_directory_returns_mapping_names(self, run, _which):
        run.side_effect = [
            mock.Mock(returncode=0, stdout="Filesystem UUID: abc\\n", stderr=""),
            mock.Mock(returncode=0, stdout="Inode: 12\\nType: directory\\n", stderr=""),
            mock.Mock(returncode=0, stdout="  13 100644 (1) 0 0 1024 31.0.cil\\n", stderr=""),
        ]
        self.assertEqual(mapping.list_mapping_ext4(pathlib.Path("system.img")), ["31.0.cil"])

    @mock.patch.object(mapping.shutil, "which", return_value=None)
    def test_missing_erofs_tool_is_inspection_error(self, _which):
        with self.assertRaisesRegex(RuntimeError, "fsck.erofs not found"):
            mapping.list_mapping_erofs(pathlib.Path("system.img"))


if __name__ == "__main__":
    unittest.main()

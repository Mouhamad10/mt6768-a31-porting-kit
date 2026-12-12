import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "a31_66_sources.py"
SPEC = importlib.util.spec_from_file_location("a31_66_sources", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def source(name: str, revision: str = "a" * 40) -> dict[str, str]:
    return {
        "name": name,
        "url": f"https://example.invalid/{name}.git",
        "branch": "stable",
        "revision": revision,
        "role": "test source",
    }


class A31SixSixSourceTests(unittest.TestCase):
    def test_accepts_a_complete_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "sources.json"
            manifest.write_text(json.dumps({"schema": 1, "sources": [source("kernel-66"), source("modules", "b" * 40)]}))
            entries = MODULE.load_manifest(manifest)
            self.assertEqual([entry["name"] for entry in entries], ["kernel-66", "modules"])

    def test_rejects_duplicate_source_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "sources.json"
            manifest.write_text(json.dumps({"schema": 1, "sources": [source("kernel"), source("kernel", "b" * 40)]}))
            with self.assertRaisesRegex(ValueError, "unique"):
                MODULE.load_manifest(manifest)

    def test_rejects_unpinned_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "sources.json"
            manifest.write_text(json.dumps({"schema": 1, "sources": [source("kernel", "main")]}))
            with self.assertRaisesRegex(ValueError, "revision"):
                MODULE.load_manifest(manifest)

    def test_project_lock_is_a_valid_manifest(self):
        entries = MODULE.load_manifest(ROOT / "sources/a31-6.6.lock.json")
        self.assertEqual(
            [entry["name"] for entry in entries],
            ["kernel-6.6", "a31-stock", "kernel-modules-6.6", "mt6768-connectivity-6.6"],
        )

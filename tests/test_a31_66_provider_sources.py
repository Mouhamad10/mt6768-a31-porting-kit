import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.a31_66_provider_sources import candidates, required_bindings


class ProviderSourceTests(unittest.TestCase):
    def test_binding_list_deduplicates_and_excludes_generic(self):
        report = {"summary": {"pass": True}, "dependencies": {
            "clocks": [{"compatible": ["mediatek,topckgen", "syscon"]},
                       {"compatible": ["mediatek,topckgen"]}]}}
        self.assertEqual(required_bindings(report), ["mediatek,mt6358",
                         "mediatek,mt6768-mmc", "mediatek,mt6768-pwrap", "mediatek,topckgen"])

    def test_failed_dependency_audit_rejected(self):
        with self.assertRaises(ValueError):
            required_bindings({"summary": {"pass": False}})

    def test_committed_driver_candidate_and_object_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            git("init")
            git("config", "user.name", "Fixture")
            git("config", "user.email", "fixture@example.invalid")
            drivers = root / "drivers" / "clk"
            drivers.mkdir(parents=True)
            (drivers / "clock.c").write_text('static const char *binding = "mediatek,topckgen";\n')
            (drivers / "other.c").write_text('static const char *binding = "mediatek,topckgen-extra";\n')
            (drivers / "note.txt").write_text('"mediatek,topckgen"\n')
            (drivers / "Makefile").write_text('obj-$(CONFIG_TEST_CLK) += clock.o\n')
            git("add", ".")
            git("commit", "-m", "fixture")
            self.assertEqual(candidates(root, "mediatek,topckgen"), [{
                "path": "drivers/clk/clock.c", "direct_object_rules": [{
                    "file": "drivers/clk/Makefile", "rule": "obj-$(CONFIG_TEST_CLK) += clock.o"}]}])
            self.assertEqual(candidates(root, "mediatek,missing"), [])

    def test_git_failure_not_reported_as_missing_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                candidates(Path(tmp), "mediatek,topckgen")

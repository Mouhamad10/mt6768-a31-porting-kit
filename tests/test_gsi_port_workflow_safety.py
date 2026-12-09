"""Regression checks for boot-critical release gates in the port workflow."""
from pathlib import Path
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/gsi-port.yml"


class GsiPortWorkflowSafetyTests(unittest.TestCase):
    def test_split_sepolicy_failure_blocks_repack(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("SELinux policy release gate:", text)
        self.assertIn('accepted = {"PASS", "PASS_ASSUMED_POLICY_VERSION"}', text)
        self.assertIn("image repack is blocked", text)
        self.assertIn("Exact A315F Vendor policy inputs are required", text)


if __name__ == "__main__":
    unittest.main()

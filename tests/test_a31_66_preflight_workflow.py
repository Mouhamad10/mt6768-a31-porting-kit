import unittest
from pathlib import Path


WORKFLOW = Path(__file__).parents[1] / ".github/workflows/a31-6.6-preflight.yml"


class PreflightWorkflowContractTests(unittest.TestCase):
    def test_artifact_round_trip_is_local_and_permissions_are_unique(self):
        text = WORKFLOW.read_text()
        self.assertEqual(text.count("\npermissions:\n"), 1)
        self.assertIn("  actions: read\n", text)
        self.assertIn("  contents: read\n", text)
        self.assertNotIn("Download uploaded integration bundle", text)
        self.assertIn("zip -qr a31-integration-roundtrip.zip", text)
        self.assertIn("unzip -q a31-integration-roundtrip.zip", text)
        self.assertIn("a31-integration-archive-verification.json", text)


if __name__ == "__main__":
    unittest.main()

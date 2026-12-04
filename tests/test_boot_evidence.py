import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from boot_evidence import extract


class EvidenceTests(unittest.TestCase):
    def test_extract_order_and_types(self):
        log = (
            "boot ok\\n"
            "avc: denied { read }\\n"
            "Fatal signal 11 (SIGSEGV)\\n"
            "Kernel panic - not syncing: test\\n"
        )
        result = extract(log)
        self.assertEqual(result["event_count"], 3)
        self.assertEqual(
            [item["type"] for item in result["events"]],
            ["selinux_denial", "tombstone", "kernel_fault"],
        )
        self.assertEqual([item["line"] for item in result["events"]], [2, 3, 4])

    def test_pid_clustering(self):
        result = extract(
            "Service foo pid 123 exited with status 1\\n"
            "Service foo pid 999 exited with status 1\\n"
        )
        self.assertEqual(len(result["clusters"]), 1)
        self.assertEqual(result["clusters"][0]["count"], 2)

    def test_limits_excerpt(self):
        result = extract("CANNOT LINK EXECUTABLE: library missing\\n")
        self.assertEqual(result["events"][0]["type"], "linker_missing")
        self.assertTrue(result["limitations"])

    def test_max_events_keeps_clusters_consistent(self):
        log = (
            "avc: denied { read }\\n"
            "Kernel panic - not syncing: first\\n"
            "Fatal signal 11 (SIGSEGV)\\n"
        )
        result = extract(log, max_events=1)
        self.assertEqual(result["event_count"], 1)
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(len(result["clusters"]), 1)
        self.assertEqual(result["clusters"][0]["type"], "selinux_denial")
        self.assertEqual(result["clusters"][0]["count"], 1)
        self.assertTrue(result["truncated"])

    def test_max_events_exact_limit_is_not_truncated(self):
        result = extract("avc: denied\\n", max_events=1)
        self.assertEqual(result["event_count"], 1)
        self.assertNotIn("truncated", result)

    def test_invalid_limits_are_rejected(self):
        with self.assertRaises(ValueError):
            extract("avc: denied", max_events=0)
        with self.assertRaises(ValueError):
            extract("avc: denied", limit=0)


if __name__ == "__main__":
    unittest.main()

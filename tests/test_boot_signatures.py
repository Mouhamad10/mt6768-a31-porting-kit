import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATABASE = ROOT / "tools" / "boot-signatures.json"


class BootSignatureDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(DATABASE.read_text())
        cls.signatures = {item["id"]: item for item in cls.data["signatures"]}

    def test_signature_ids_are_unique(self):
        ids = [item["id"] for item in self.data["signatures"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_selinux_policy_v29_xperm_failure(self):
        signature = self.signatures["selinux-policy-v29-ioctl-xperm"]
        sample = "libsepol.avtab_write_item: policy version 29 does not support ioctl extendedpermissions"
        self.assertEqual("fatal", signature["severity"])
        self.assertRegex(sample, re.compile(signature["regex"]))

    def test_duplicate_wvkprov_property_prefix_failure(self):
        signature = self.signatures["property-context-duplicate-wvkprov-prefix"]
        sample = "Duplicate prefix match detected for 'init.svc.vendor.wvkprov_server_hal'"
        self.assertEqual("fatal", signature["severity"])
        self.assertRegex(sample, re.compile(signature["regex"]))


if __name__ == "__main__":
    unittest.main()

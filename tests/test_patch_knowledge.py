import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATABASE = ROOT / "gsi" / "patch_knowledge.json"


class PatchKnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = json.loads(DATABASE.read_text(encoding="utf-8"))

    def test_schema_and_unique_ids(self):
        self.assertEqual("a31-gsi-patch-knowledge-v1", self.db["schema"])
        ids = [item["id"] for item in self.db["patches"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_entry_is_review_only(self):
        required = {
            "id", "name", "subsystem", "scope", "source_file",
            "source_section", "conditions", "required_evidence",
            "validation", "automation_class", "auto_apply"
        }
        for item in self.db["patches"]:
            with self.subTest(patch=item.get("id")):
                self.assertTrue(required.issubset(item))
                self.assertFalse(item["auto_apply"])

    def test_binary_offsets_require_exact_artifact_identity(self):
        for item in self.db["patches"]:
            if item.get("offsets"):
                with self.subTest(patch=item["id"]):
                    self.assertTrue(item.get("requires_exact_file_sha256"))
                    self.assertTrue(item.get("requires_elf_build_id"))
                    self.assertFalse(item["auto_apply"])

    def test_known_evidence_conflicts_are_explicit(self):
        ids = {item["id"] for item in self.db["unresolved_facts"]}
        self.assertIn("partition_limit_conflict", ids)
        self.assertIn("model_variant_mismatch", ids)
        self.assertIn("android_api_ceiling_conflict", ids)

    def test_rom_outcomes_and_known_failures_are_retained(self):
        self.assertGreater(len(self.db["rom_outcomes"]), 0)
        self.assertGreater(len(self.db["known_failures"]), 0)

    def test_android17_netlink_xperm_failure_is_recorded_as_audit_only(self):
        failure = next(x for x in self.db["known_failures"]
                       if x["id"] == "oneui17_a31_netlink_xperm_policycap_review")
        self.assertIn("netlink_xperm", failure["symptom"])
        self.assertIn("audit-only", failure["automation"])
        unresolved = {x["id"] for x in self.db["unresolved_facts"]}
        self.assertIn("oneui95_exact_kernel_sepolicy_fcm_missing", unresolved)
        self.assertIn("oneui95_active_nlmsg_xperm_rule_usage_unverified", unresolved)

    def test_nofail_fstab_regression_is_preserved(self):
        patch = next(x for x in self.db["patches"] if x["id"] == "fstab.product_delete_not_nofail")
        self.assertFalse(patch["auto_apply"])
        self.assertIn("nofail", patch["known_bad_alternative"])
        failures = {x["id"] for x in self.db["known_failures"]}
        self.assertIn("fstab.nofail_regression", failures)

    def test_knox_override_is_not_automatable(self):
        item = next(x for x in self.db["patches"] if x["id"] == "knox.integrity_bypass")
        self.assertEqual("security_sensitive_no_automation", item["automation_class"])
        self.assertFalse(item["auto_apply"])


if __name__ == "__main__":
    unittest.main()

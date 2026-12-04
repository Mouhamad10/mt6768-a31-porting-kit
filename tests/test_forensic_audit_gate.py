import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import forensic_audit_gate as gate


def bridge_fixture(read_errors=None, mutations=None, conflicts=None, status="AUDIT_OR_DRY_RUN"):
    comparison = {
        "ro.product.device": {"conflict": False},
        "ro.product.model": {"conflict": False},
        "ro.build.fingerprint": {"conflict": False},
    }
    for key in conflicts or []:
        comparison[key] = {"conflict": True}
    return {
        "status": status,
        "property_comparison": comparison,
        "property_read_errors": read_errors or {"system": [], "vendor": []},
        "mutations": mutations or [],
    }


def capacity_fixture(status="PASS_FIT", image_size=1000, limit=1200, verified=True):
    fits = verified and status == "PASS_FIT" and image_size <= limit
    return {
        "status": status,
        "capacity_verified": verified,
        "system_image_size_bytes": image_size,
        "system_partition_limit_bytes": limit,
        "fits_current_system_partition": fits if verified else None,
        "oversize_bytes": max(0, image_size - limit) if verified else None,
        "capacity_gate_passed": fits,
        "flash_ready": False,
        "flash_readiness_status": "NOT_ESTABLISHED_CAPACITY_AUDIT_ONLY",
        "system_partition_resize_status": "not_verified",
        "system_partition_group": None,
        "system_partition_group_maximum_size_bytes": None,
        "system_partition_group_headroom_bytes": None,
        "system_partition_resize_candidate_bytes": None,
        "system_partition_resize_growth_bytes": None,
        "system_partition_resize_candidate_fits_stock_group": None,
        "system_partition_group_headroom_after_resize_bytes": None,
        "system_partition_resize_candidate_status": "NOT_VERIFIED",
    }


def fixtures(policy_status="PASS", assumed=False, returncode=0, output_size=4096,
             compatible=True, vintf_complete=True, parse_errors=None, variant_mismatch=False):
    sepolicy = {
        "status": policy_status, "returncode": returncode, "output_policy_size": output_size,
        "kernel_version_assumed": assumed, "kernel_sepolicy_version": "31",
        "target_kernel_policy_max": 31, "target_kernel_policy_compatible": compatible,
        "target_kernel_feature_compatible": True,
        "reason": "fixture", "stderr": "",
    }
    pair = {
        "target": {"model": "SM-A315F", "kernel": "4.14.357", "reported_bpf_backport": "5.15", "kernel_test_status": "openwrt_only"},
        "system": {"sdk": 37},
        "vendor": {"vndk": 31, "fingerprint": "samsung/a31nsxx/a31:12/A315GXXU5DXJ1"},
        "variant_mismatch": variant_mismatch, "boot_compatibility": "NOT_ASSESSED",
        "flash_readiness": "NOT_ASSESSED",
    }
    vintf = {
        "comparison_complete": vintf_complete, "parse_errors": parse_errors or [],
        "donor_only_entries": [{}, {}, {}], "assessment": "static XML inventory comparison only",
        "matrix_compatibility": {"status": "PASS", "framework": {"missing_required": []}, "device": {"missing_required": []}},
    }
    return sepolicy, pair, vintf, bridge_fixture(), capacity_fixture()


class ForensicAuditGateTests(unittest.TestCase):
    def test_exact_success_passes(self):
        report = gate.assess(*fixtures())
        self.assertEqual(report["status"], "AUDIT_COMPLETE")
        self.assertTrue(report["ci_gate_passed"])
        self.assertEqual(report["selinux"]["result"], "PASS_EXACT_FCM")

    def test_assumed_version_is_not_mislabeled_exact(self):
        report = gate.assess(*fixtures(policy_status="PASS_ASSUMED_POLICY_VERSION", assumed=True))
        self.assertEqual(report["status"], "AUDIT_COMPLETE_WITH_ASSUMPTIONS")
        self.assertTrue(report["ci_gate_passed"])
        self.assertEqual(report["selinux"]["result"], "PASS_ASSUMED_VERSION")
        self.assertTrue(any("explicit fallback" in x for x in report["warnings"]))

    def test_kernel_feature_mismatch_fails_ci_gate(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        sepolicy["status"] = "TARGET_KERNEL_FEATURE_INCOMPATIBLE"
        sepolicy["returncode"] = 0
        sepolicy["output_policy_size"] = 4096
        sepolicy["target_kernel_feature_compatible"] = False
        sepolicy["unsupported_policy_features"] = ["netlink_xperm_policycap"]
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["ci_gate_passed"])
        self.assertTrue(report["selinux"]["host_compile_passed"])
        self.assertEqual(report["selinux"]["result"], "HOST_COMPILE_PASS_TARGET_FEATURE_INCOMPATIBLE")
        self.assertTrue(any("netlink_xperm" in x for x in report["blockers"]))

    def test_failed_assumed_compile_fails_ci_gate(self):
        report = gate.assess(*fixtures(policy_status="FAIL_ASSUMED_POLICY_VERSION",
                                       assumed=True, returncode=255, output_size=0))
        self.assertEqual(report["status"], "AUDIT_FAILED")
        self.assertFalse(report["ci_gate_passed"])
        self.assertTrue(any("Host secilc compilation" in x for x in report["blockers"]))

    def test_vintf_grouped_empty_parse_errors_are_zero(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        vintf["parse_errors"] = {"target": [], "donor": []}
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["ci_gate_passed"])
        self.assertEqual(report["vintf"]["parse_error_count"], 0)

    def test_vintf_grouped_parse_errors_fail_gate(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        vintf["parse_errors"] = {"target": [{"file": "bad.xml"}], "donor": []}
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["ci_gate_passed"])
        self.assertEqual(report["vintf"]["parse_error_count"], 1)

    def test_policycap_without_active_nlmsg_rule_blocks_until_verified(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures(policy_status="TARGET_KERNEL_FEATURE_UNVERIFIED", assumed=True)
        sepolicy["target_kernel_feature_compatible"] = None
        sepolicy["cil_features"] = {
            "netlink_xperm_policycap": True, "nlmsg_xperm": False,
            "active_nlmsg_xperm_rule_count": 0,
        }
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["ci_gate_passed"])
        self.assertTrue(report["selinux"]["host_compile_passed"])
        self.assertEqual(report["selinux"]["result"], "HOST_COMPILE_PASS_TARGET_FEATURE_UNVERIFIED")
        self.assertTrue(any("active nlmsg allowx references were not proven" in x for x in report["blockers"]))

    def test_vintf_matrix_required_hal_gap_fails_compatibility_gate(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        vintf["matrix_compatibility"] = {
            "status": "FAIL",
            "framework": {"missing_required": [{"package": "android.hardware.foo"}]},
            "device": {"missing_required": []},
        }
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["audit_execution_passed"])
        self.assertFalse(report["compatibility_gate_passed"])
        self.assertEqual(report["vintf"]["matrix_status"], "FAIL")
        self.assertTrue(any("missing required HALs" in x for x in report["blockers"]))

    def test_vintf_matrix_partial_coverage_is_explicit_warning(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        vintf["matrix_compatibility"] = {
            "status": "PASS_WITH_PARTIAL_COVERAGE",
            "framework": {"missing_required": []},
            "device": {"missing_required": []},
        }
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["compatibility_gate_passed"])
        self.assertTrue(any("remain unverified" in x for x in report["warnings"]))

    def test_missing_vintf_matrix_assessment_fails_closed(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        vintf.pop("matrix_compatibility")
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["compatibility_gate_passed"])
        self.assertTrue(any("missing or unverified" in x for x in report["blockers"]))

    def test_unused_netlink_declarations_are_not_called_unproven(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        sepolicy["cil_features"] = {
            "netlink_xperm_policycap": True,
            "nlmsg_token_count": 1,
            "active_nlmsg_xperm_rule_count": 0,
            "unclassified_xperm_rule_count": 0,
        }
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["compatibility_gate_passed"])
        self.assertFalse(any("dependency remains unproven" in x for x in report["warnings"]))

    def test_missing_pair_assessment_fails_closed(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        pair.pop("vendor")
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["audit_execution_passed"])
        self.assertFalse(report["ci_gate_passed"])
        self.assertFalse(report["pair_assessment_complete"])
        self.assertTrue(any("pair assessment is missing or incomplete" in x for x in report["blockers"]))

    def test_variant_mismatch_fails_compatibility_gate_but_completes_audit(self):
        report = gate.assess(*fixtures(variant_mismatch=True))
        self.assertEqual(report["status"], "AUDIT_COMPLETE_WITH_COMPATIBILITY_BLOCKERS")
        self.assertTrue(report["audit_execution_passed"])
        self.assertFalse(report["compatibility_gate_passed"])
        self.assertFalse(report["ci_gate_passed"])
        self.assertEqual(report["pair"]["flash_readiness"], "NOT_ASSESSED")

    def test_wrong_target_model_or_kernel_fails_pair_identity_gate(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        pair["target"]["model"] = "SM-A315G"
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["pair_assessment_complete"])
        self.assertFalse(report["ci_gate_passed"])
        self.assertFalse(report["target_identity_valid"])
        pair["target"]["model"] = "SM-A315F"
        pair["target"]["kernel"] = "6.1.0"
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["pair_assessment_complete"])
        self.assertFalse(report["target_identity_valid"])

    def test_vintf_parse_errors_fail_gate(self):
        report = gate.assess(*fixtures(parse_errors=[{"file": "broken.xml"}]))
        self.assertFalse(report["ci_gate_passed"])
        self.assertEqual(report["vintf"]["parse_error_count"], 1)

    def test_oversize_system_image_is_informational_not_a_compatibility_blocker(self):
        sepolicy, pair, vintf, bridge, _ = fixtures()
        capacity = capacity_fixture(status="BLOCKED_OVERSIZE", image_size=1300, limit=1200)
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["audit_execution_passed"])
        self.assertTrue(report["compatibility_gate_passed"])
        self.assertTrue(report["ci_gate_passed"])
        self.assertFalse(report["system_capacity"]["capacity_gate_passed"])
        self.assertEqual(report["system_capacity"]["oversize_bytes"], 100)
        self.assertTrue(any("informational" in x for x in report["warnings"]))

    def test_operator_supplied_capacity_is_an_explicit_assumption(self):
        sepolicy, pair, vintf, bridge, capacity = fixtures()
        capacity["capacity_evidence_level"] = "operator_supplied_not_independently_verified"
        capacity["capacity_verification_scope"] = "operator supplied; no live device LP report"
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["compatibility_gate_passed"])
        self.assertEqual(
            "operator_supplied_not_independently_verified",
            report["system_capacity"]["capacity_evidence_level"],
        )
        self.assertTrue(any("operator-supplied" in x for x in report["warnings"]))
        self.assertFalse(report["system_capacity"]["flash_ready"])

    def test_stock_group_headroom_is_reported_but_not_flash_permission(self):
        sepolicy, pair, vintf, bridge, _ = fixtures()
        capacity = capacity_fixture(status="BLOCKED_OVERSIZE", image_size=1300, limit=1200)
        capacity.update({
            "system_partition_group": "main",
            "system_partition_group_headroom_bytes": 589725696,
            "system_partition_resize_candidate_bytes": 2097152,
            "system_partition_resize_growth_bytes": 1048576,
            "system_partition_resize_candidate_fits_stock_group": True,
            "system_partition_group_headroom_after_resize_bytes": 588677120,
            "system_partition_resize_candidate_status": "STOCK_GROUP_HEADROOM_SUFFICIENT_LIVE_DEVICE_CONFIRMATION_REQUIRED",
        })
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["compatibility_gate_passed"])
        self.assertTrue(report["ci_gate_passed"])
        self.assertTrue(report["system_capacity"]["capacity_gate_passed"])
        self.assertTrue(report["system_capacity"]["resize_required"])
        self.assertFalse(report["system_capacity"]["flash_ready"])
        self.assertEqual(
            "REQUIRES_LP_RESIZE_AND_LIVE_METADATA_CONFIRMATION",
            report["system_capacity"]["deployment_status"],
        )
        self.assertTrue(report["system_capacity"]["resize_candidate_fits_stock_group"])
        self.assertTrue(any("not flash permission" in x for x in report["warnings"]))

    def test_capacity_fit_does_not_mark_forensic_image_flash_ready(self):
        sepolicy, pair, vintf, bridge, _ = fixtures()
        capacity = capacity_fixture(status="PASS_FIT", image_size=1000, limit=1200)
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["system_capacity"]["capacity_gate_passed"])
        self.assertFalse(report["system_capacity"]["flash_ready"])
        self.assertEqual(
            "NOT_ESTABLISHED_CAPACITY_AUDIT_ONLY",
            report["system_capacity"]["flash_readiness_status"],
        )

    def test_unverified_system_capacity_is_informational_and_not_a_flash_claim(self):
        sepolicy, pair, vintf, bridge, _ = fixtures()
        capacity = capacity_fixture(status="CAPACITY_UNVERIFIED", verified=False)
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["audit_execution_passed"])
        self.assertTrue(report["compatibility_gate_passed"])
        self.assertTrue(report["ci_gate_passed"])
        self.assertFalse(report["system_capacity"]["flash_ready"])
        self.assertTrue(any("not independently certified" in x for x in report["warnings"]))

    def test_missing_vendor_bridge_fails_closed(self):
        sepolicy, pair, vintf, _, capacity = fixtures()
        report = gate.assess(sepolicy, pair, vintf, {}, capacity)
        self.assertFalse(report["audit_execution_passed"])
        self.assertFalse(report["ci_gate_passed"])
        self.assertTrue(any("Vendor/System property bridge audit is incomplete" in x
                            for x in report["blockers"]))

    def test_vendor_bridge_property_read_errors_fail_execution(self):
        sepolicy, pair, vintf, _, capacity = fixtures()
        bridge = bridge_fixture(read_errors={"system": ["system/build.prop"], "vendor": []})
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["audit_execution_passed"])
        self.assertEqual(report["vendor_bridge"]["property_read_error_count"], 1)

    def test_vendor_bridge_mutations_fail_readonly_audit(self):
        sepolicy, pair, vintf, _, capacity = fixtures()
        bridge = bridge_fixture(mutations=[{"path": "vendor/build.prop"}])
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertFalse(report["audit_execution_passed"])
        self.assertEqual(report["vendor_bridge"]["mutation_count"], 1)

    def test_vendor_bridge_property_conflicts_fail_compatibility_gate(self):
        sepolicy, pair, vintf, _, capacity = fixtures()
        bridge = bridge_fixture(conflicts=["ro.product.device"])
        report = gate.assess(sepolicy, pair, vintf, bridge, capacity)
        self.assertTrue(report["audit_execution_passed"])
        self.assertFalse(report["compatibility_gate_passed"])
        self.assertTrue(any("ro.product.device" in x for x in report["blockers"]))

    def test_cli_writes_json_and_markdown_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy, pair, vintf, bridge, capacity = fixtures(policy_status="FAIL_ASSUMED_POLICY_VERSION",
                                                    assumed=True, returncode=255, output_size=0)
            capacity = capacity_fixture()
            for name, data in (("policy", policy), ("pair", pair), ("vintf", vintf), ("bridge", bridge), ("capacity", capacity)):
                (root / f"{name}.json").write_text(json.dumps(data))
            cmd = [sys.executable, str(Path(gate.__file__)),
                   "--sepolicy", str(root / "policy.json"), "--pair", str(root / "pair.json"),
                   "--vintf", str(root / "vintf.json"), "--bridge", str(root / "bridge.json"),
                   "--capacity", str(root / "capacity.json"), "--output", str(root / "summary.json"),
                   "--summary", str(root / "summary.md")]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            saved = json.loads((root / "summary.json").read_text())
            self.assertEqual(saved["status"], "AUDIT_FAILED")
            self.assertIn("Split SELinux policy", (root / "summary.md").read_text())


if __name__ == "__main__":
    unittest.main()

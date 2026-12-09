import json
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "a31_66_inventory.py"
EBPF_SCRIPT = ROOT / "tools" / "a31_66_ebpf_contract.py"


class A31SixSixInventoryTests(unittest.TestCase):
    def test_marks_missing_a31_roots_as_requiring_a_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stock, base, report = tmp / "stock", tmp / "base", tmp / "report.json"
            (stock / "arch/arm64/boot/dts/mediatek/a31").mkdir(parents=True)
            (stock / "drivers/misc/mediatek/lcm/smcdsd_panel").mkdir(parents=True)
            base.mkdir()
            subprocess.run(
                ["python3", str(SCRIPT), "--a31-stock", str(stock), "--kernel-66", str(base), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            states = {row["component"]: row["state"] for row in data["components"]}
            self.assertEqual(states["board-device-tree"], "requires-port")
            self.assertEqual(states["display"], "requires-port")
            self.assertEqual(states["soc-device-tree"], "source-not-found")
            self.assertFalse(data["summary"]["flashable"])

    def test_marks_matching_path_for_api_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stock, base, report = tmp / "stock", tmp / "base", tmp / "report.json"
            for root in (stock, base):
                (root / "arch/arm64/boot/dts/mediatek/a31").mkdir(parents=True)
            subprocess.run(
                ["python3", str(SCRIPT), "--a31-stock", str(stock), "--kernel-66", str(base), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            row = next(row for row in data["components"] if row["component"] == "board-device-tree")
            self.assertEqual(row["state"], "needs-api-review")

    def test_accepts_a_complete_ebpf_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            config, report = tmp / ".config", tmp / "report.json"
            config.write_text("\n".join((
                "CONFIG_BPF_SYSCALL=y",
                "CONFIG_BPF_JIT=y",
                "CONFIG_BPF_JIT_ALWAYS_ON=y",
                "CONFIG_BPF_LSM=y",
                "CONFIG_CGROUP_BPF=y",
                "CONFIG_DEBUG_INFO_BTF=y",
            )) + "\n")
            subprocess.run(
                ["python3", str(EBPF_SCRIPT), "--config", str(config), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            self.assertTrue(data["ready"])
            self.assertEqual(data["missing"], [])

    def test_rejects_an_incomplete_ebpf_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            config, report = tmp / ".config", tmp / "report.json"
            config.write_text("CONFIG_BPF_SYSCALL=y\n")
            result = subprocess.run(
                ["python3", str(EBPF_SCRIPT), "--config", str(config), "--out", str(report)],
                check=False,
            )
            data = json.loads(report.read_text())
            self.assertEqual(result.returncode, 1)
            self.assertIn("CONFIG_BPF_JIT", data["missing"])


if __name__ == "__main__":
    unittest.main()

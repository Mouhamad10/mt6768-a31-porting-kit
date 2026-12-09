import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "a31_66_inventory.py"

class InventoryTests(unittest.TestCase):
    def run_inventory(self, stock, base, report):
        subprocess.run([
            "python3", str(SCRIPT), "--a31-stock", str(stock),
            "--kernel-66", str(base), "--out", str(report),
        ], check=True)
        return json.loads(report.read_text())

    def test_missing_board_roots_require_a_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stock, base, report = tmp / "stock", tmp / "base", tmp / "report.json"
            (stock / "arch/arm64/boot/dts/mediatek/a31").mkdir(parents=True)
            (stock / "drivers/misc/mediatek/lcm/smcdsd_panel").mkdir(parents=True)
            base.mkdir()
            data = self.run_inventory(stock, base, report)
            states = {x["component"]: x["state"] for x in data["components"]}
            self.assertEqual("requires-port", states["board-device-tree"])
            self.assertEqual("requires-port", states["display"])
            self.assertFalse(data["summary"]["flashable"])

    def test_matching_path_still_requires_api_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stock, base, report = tmp / "stock", tmp / "base", tmp / "report.json"
            for root in (stock, base):
                (root / "arch/arm64/boot/dts/mediatek/a31").mkdir(parents=True)
            data = self.run_inventory(stock, base, report)
            row = next(x for x in data["components"] if x["component"] == "board-device-tree")
            self.assertEqual("needs-api-review", row["state"])

if __name__ == "__main__":
    unittest.main()

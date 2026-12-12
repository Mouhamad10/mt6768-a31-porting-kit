import json
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "a31_66_inventory.py"
EBPF_SCRIPT = ROOT / "tools" / "a31_66_ebpf_contract.py"
BUNDLE_SCRIPT = ROOT / "tools" / "a31_66_source_bundle.py"
BOARD_DTS_AUDIT_SCRIPT = ROOT / "tools" / "a31_66_board_dts_audit.py"
FOUNDATIONS_SCRIPT = ROOT / "tools" / "a31_66_dts_foundations.py"
BUILD_GATE_SCRIPT = ROOT / "tools" / "a31_66_build_gate.py"
S2MU106_INVENTORY_SCRIPT = ROOT / "tools" / "a31_66_s2mu106_inventory.py"
FUEL_GAUGE_CONTRACT_SCRIPT = ROOT / "tools" / "a31_66_fuel_gauge_contract.py"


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

    def test_marks_module_provided_soc_dts_for_api_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stock, base, modules, report = tmp / "stock", tmp / "base", tmp / "modules", tmp / "report.json"
            for root in (stock, modules):
                (root / "arch/arm64/boot/dts/mediatek").mkdir(parents=True)
                (root / "arch/arm64/boot/dts/mediatek/mt6768.dts").touch()
            base.mkdir()
            subprocess.run(
                ["python3", str(SCRIPT), "--a31-stock", str(stock), "--kernel-66", str(base), "--kernel-modules", str(modules), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            row = next(row for row in data["components"] if row["component"] == "soc-device-tree")
            self.assertEqual(row["state"], "needs-api-review")
            self.assertEqual(row["base_paths_with_same_name"], ["kernel-modules-6.6:arch/arm64/boot/dts/mediatek/mt6768.dts"])

    def test_marks_module_provided_mmc_for_api_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stock, base, modules, report = tmp / "stock", tmp / "base", tmp / "modules", tmp / "report.json"
            (stock / "drivers/mmc/host/mediatek").mkdir(parents=True)
            (modules / "drivers/mmc/host").mkdir(parents=True)
            (modules / "drivers/mmc/host/mtk-mmc.c").touch()
            base.mkdir()
            subprocess.run(
                ["python3", str(SCRIPT), "--a31-stock", str(stock), "--kernel-66", str(base), "--kernel-modules", str(modules), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            row = next(row for row in data["components"] if row["component"] == "storage")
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

    def test_accepts_a_complete_mt6768_source_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            modules, connectivity, report = tmp / "modules", tmp / "connectivity", tmp / "report.json"
            requirements = {
                modules: (
                    "kernel/configs/mt6768_overlay.config",
                    "arch/arm64/boot/dts/mediatek/mt6768.dts",
                    "drivers/pinctrl/mediatek/pinctrl-mt6768.c",
                    "drivers/clk/mediatek/clk-mt6768.c",
                    "drivers/mmc/host/mtk-mmc.c",
                    "drivers/soc/mediatek/mtk-scpsys-mt6768.c",
                    "sound/soc/mediatek/mt6768/mt6768-afe-pcm.c",
                ),
                connectivity: (
                    "wlan/core/gen4m/Kbuild.6768",
                    "wlan/core/gen4m/build/connac1x/6768/BUILD.bazel",
                    "wlan/core/gen4m/os/linux/plat/mt6768/plat_priv.c",
                    "bt/mt66xx/Kbuild",
                    "fmradio/Build/mt6631/Kbuild",
                ),
            }
            for root, paths in requirements.items():
                for path in paths:
                    candidate = root / path
                    candidate.parent.mkdir(parents=True, exist_ok=True)
                    candidate.touch()
            (modules / "kernel/configs/mt6768_overlay.config").write_text("\n".join((
                "CONFIG_PINCTRL_MT6768=m",
                "CONFIG_MTK_COMBO_CHIP_CONSYS_6768=y",
                "CONFIG_COMMON_CLK_MT6768=m",
                "CONFIG_SND_SOC_MT6768=m",
                "CONFIG_SND_SOC_MT6768_MT6358=m",
            )) + "\n")
            subprocess.run(
                ["python3", str(BUNDLE_SCRIPT), "--kernel-modules", str(modules), "--connectivity", str(connectivity), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            self.assertTrue(data["source_bundle_ready"])
            self.assertFalse(data["flashable"])

    def test_rejects_a_partial_mt6768_source_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            modules, connectivity, report = tmp / "modules", tmp / "connectivity", tmp / "report.json"
            modules.mkdir()
            connectivity.mkdir()
            result = subprocess.run(
                ["python3", str(BUNDLE_SCRIPT), "--kernel-modules", str(modules), "--connectivity", str(connectivity), "--out", str(report)],
                check=False,
            )
            data = json.loads(report.read_text())
            self.assertEqual(result.returncode, 1)
            self.assertFalse(data["source_bundle_ready"])

    def test_audits_board_labels_without_claiming_a_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            board, soc, report = tmp / "board.dts", tmp / "soc.dts", tmp / "report.json"
            board.write_text("&uart0 { status = \"okay\"; };\n&missing_node { };\n")
            soc.write_text("uart0: serial@0 { };\nother: node@1 { };\n")
            subprocess.run(
                ["python3", str(BOARD_DTS_AUDIT_SCRIPT), "--board-dts", str(board), "--soc-dts", str(soc), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            self.assertEqual(data["resolved_by_board"], [])
            self.assertEqual(data["resolved_by_soc"], ["uart0"])
            self.assertEqual(data["unresolved_by_soc"], ["missing_node"])
            self.assertFalse(data["summary"]["flashable"])

    def test_counts_board_local_labels_as_resolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            board, soc, report = tmp / "board.dts", tmp / "soc.dts", tmp / "report.json"
            board.write_text("local: node@0 { };\n&local { status = \"okay\"; };\n")
            soc.write_text("other: node@1 { };\n")
            subprocess.run(
                ["python3", str(BOARD_DTS_AUDIT_SCRIPT), "--board-dts", str(board), "--soc-dts", str(soc), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            self.assertEqual(data["resolved_by_board"], ["local"])
            self.assertEqual(data["summary"]["unresolved_count"], 0)

    def test_rejects_a_missing_dts_foundation_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            manifest, modules, report = tmp / "manifest.json", tmp / "modules", tmp / "report.json"
            modules.mkdir()
            manifest.write_text(json.dumps({
                "schema": 1, "flashable": False,
                "labels": {"example": {"state": "candidate-requires-api-review", "candidate": "missing.dtsi"}},
            }))
            result = subprocess.run(
                ["python3", str(FOUNDATIONS_SCRIPT), "--manifest", str(manifest), "--kernel-modules", str(modules), "--out", str(report)],
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)

    def test_build_gate_requires_an_explicit_a31_dtb_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            modules, report = tmp / "modules", tmp / "report.json"
            makefile = modules / "arch/arm64/boot/dts/mediatek/Makefile"
            makefile.parent.mkdir(parents=True)
            makefile.write_text("dtb-$(CONFIG_ARCH_MEDIATEK) += mt6768-evb.dtb\n")
            subprocess.run(
                ["python3", str(BUILD_GATE_SCRIPT), "--kernel-modules", str(modules), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            self.assertFalse(data["summary"]["a31_dtb_target_ready"])
            self.assertEqual(data["mt6768_dtb_targets"], ["mt6768-evb.dtb"])

    def test_build_gate_requires_mt6768_base_and_a31_dtbo_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            modules, stock, report = tmp / "modules", tmp / "stock", tmp / "report.json"
            makefile = modules / "arch/arm64/boot/dts/mediatek/Makefile"
            overlay = modules / "arch/arm64/boot/dts/mediatek/a31/a31_cis_ser_w00_r00.dts"
            stock_overlay = stock / "arch/arm64/boot/dts/mediatek/a31/a31_cis_ser_w00_r03.dts"
            makefile.parent.mkdir(parents=True)
            overlay.parent.mkdir(parents=True)
            stock_overlay.parent.mkdir(parents=True)
            makefile.write_text(
                "dtb-$(CONFIG_ARCH_MEDIATEK) += mt6768.dtb\n"
                "dtbo-$(CONFIG_ARCH_MEDIATEK) += a31_cis_ser_w00_r00.dtbo\n"
            )
            overlay.write_text("/dts-v1/;\n/plugin/;\n")
            stock_overlay.write_text("/dts-v1/;\n/plugin/;\n")
            subprocess.run(
                ["python3", str(BUILD_GATE_SCRIPT), "--kernel-modules", str(modules),
                 "--a31-stock", str(stock), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            self.assertTrue(data["base_dtb_target_ready"])
            self.assertTrue(data["a31_dtbo_source_present"])
            self.assertTrue(data["summary"]["a31_dtb_target_ready"])
            self.assertEqual(data["stock_a31_dtbo_sources"], [
                "arch/arm64/boot/dts/mediatek/a31/a31_cis_ser_w00_r03.dts"
            ])

    def test_inventories_s2mu106_donor_without_copying_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            donor, target, report = tmp / "donor", tmp / "target", tmp / "report.json"
            subtree = donor / "kernel/kernel_device_modules-6.6"
            required = (
                "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/s2mu106_core.c",
                "drivers/misc/mediatek/ssdev_in_mtk/mfd/slsi/s2mu106/s2mu106_irq.c",
                "drivers/misc/mediatek/ssdev_in_mtk/muic/s2mu106-muic.c",
                "drivers/misc/mediatek/ssdev_in_mtk/muic/s2mu106-muic-afc.c",
                "drivers/misc/mediatek/ssdev_in_mtk/typec/slsi/s2mu106/s2mu106-usbpd.c",
                "include/linux/ssdev_in_mtk/mfd/samsung/s2mu106.h",
            )
            for path in required:
                candidate = subtree / path
                candidate.parent.mkdir(parents=True, exist_ok=True)
                candidate.touch()
            target.mkdir()
            subprocess.run(
                ["python3", str(S2MU106_INVENTORY_SCRIPT), "--donor", str(donor), "--target", str(target), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            self.assertTrue(data["summary"]["mfd_muic_usbpd_donor_complete"])
            self.assertTrue(data["summary"]["target_has_no_s2mu106_stack"])
            self.assertTrue(data["summary"]["fuel_gauge_port_blocked"])
            self.assertEqual(data["summary"]["target_missing_donor_headers_count"], 0)

    def test_fuel_gauge_contract_identifies_vendor_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stock, kernel, modules, report = tmp / "stock", tmp / "kernel", tmp / "modules", tmp / "report.json"
            source = stock / "drivers/battery/fuelgauge/s2mu106_fuelgauge/s2mu106_fuelgauge.c"
            source.parent.mkdir(parents=True)
            source.write_text("\n".join((
                "struct power_supply_desc x;",
                "POWER_SUPPLY_EXT_PROP_FUELGAUGE_RESET",
                "#include <sec_charging_common.h>",
                "#include <linux/mfd/slsi/s2mu106/s2mu106.h>",
            )))
            (source.parent / "s2mu106_fuelgauge.h").write_text("#include <linux/mfd/slsi/s2mu106/s2mu106.h>\n")
            api = kernel / "include/linux/power_supply.h"
            api.parent.mkdir(parents=True)
            api.write_text("struct power_supply_desc {};\n")
            modules.mkdir()
            subprocess.run(
                ["python3", str(FUEL_GAUGE_CONTRACT_SCRIPT), "--a31-stock", str(stock), "--kernel-66", str(kernel), "--kernel-modules", str(modules), "--out", str(report)],
                check=True,
            )
            data = json.loads(report.read_text())
            self.assertTrue(data["summary"]["base_power_supply_api_available"])
            self.assertTrue(data["summary"]["requires_vendor_extension_port"])
            self.assertFalse(data["target_s2mu106_header_present"])




if __name__ == "__main__":
    unittest.main()

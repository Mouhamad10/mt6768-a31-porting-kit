#!/usr/bin/env python3
"""Inventory the A31 bring-up gap between its 4.14 tree and a 6.6 base.

This is deliberately read-only.  A successful generic 6.6 build is not an
A31 kernel unless the A31 board description and its device drivers have been
ported and reviewed.  The report is used to plan that work, not to copy code
blindly across kernel versions.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


# These are the A31-specific integration roots identified from the stock
# A315FXXS5DXB1 source.  The list intentionally favours boot-critical
# components before optional hardware such as cameras and NFC.
COMPONENTS = (
    ("soc-device-tree", "MT6768 SoC device tree root", ("arch/arm64/boot/dts/mediatek/mt6768.dts",), ("arch/arm64/boot/dts/mediatek/mt6768.dts",)),
    ("soc-dt-bindings", "MT6768 device-tree binding headers", (
        "include/dt-bindings/pinctrl/mt6768-pinfunc.h", "include/dt-bindings/mmc/mt6768-msdc.h",
        "include/dt-bindings/memory/mt6768-larb-port.h", "include/dt-bindings/gce/mt6768-gce.h",
        "include/dt-bindings/clock/mt6768-clk.h",
    ), (
        "include/dt-bindings/pinctrl/mt6768-pinfunc.h", "include/dt-bindings/mmc/mt6768-msdc.h",
        "include/dt-bindings/memory/mt6768-larb-port.h", "include/dt-bindings/gce/mt6768-gce.h",
        "include/dt-bindings/clock/mt6768-clk.h",
    )),
    ("board-device-tree", "A31 board DTS/DTSI and DTBO sources", (
        "arch/arm64/boot/dts/mediatek/a31", "arch/arm64/boot/dts/mediatek/k68v1_64_titan.dts",
    ), (
        "arch/arm64/boot/dts/mediatek/a31", "arch/arm64/boot/dts/mediatek/k68v1_64_titan.dts",
    )),
    ("display", "Samsung smcdsd / EA8076 panel stack", (
        "drivers/misc/mediatek/lcm/smcdsd_panel", "drivers/gpu/drm/panel/smcdsd_panel",
    ), (
        "drivers/misc/mediatek/lcm/smcdsd_panel", "drivers/gpu/drm/panel/smcdsd_panel",
    )),
    ("touch", "A31 touch-controller stack and firmware plumbing", (
        "drivers/input/touchscreen/imagis/ist4050", "drivers/input/touchscreen/mediatek",
    ), (
        "drivers/input/touchscreen/imagis/ist4050", "drivers/input/touchscreen/mediatek",
    )),
    ("power-usb", "S2MU106 PMIC, charger, fuel gauge, MUIC and USB-PD", (
        "drivers/mfd/slsi/s2mu106", "drivers/battery/charger/s2mu106_charger",
        "drivers/battery/fuelgauge/s2mu106_fuelgauge", "drivers/muic/slsi/s2mu106",
        "drivers/usb/typec/slsi/s2mu106",
    ), (
        "drivers/mfd/slsi/s2mu106", "drivers/battery/charger/s2mu106_charger",
        "drivers/battery/fuelgauge/s2mu106_fuelgauge", "drivers/muic/slsi/s2mu106",
        "drivers/usb/typec/slsi/s2mu106",
    )),
    ("storage", "MT6768 eMMC host", ("drivers/mmc/host/mediatek",), ("drivers/mmc/host/mtk-mmc.c",)),
    ("data-crypto", "Samsung data-encryption support", ("security/sdp",), ("security/sdp",)),
    ("modem", "MediaTek CCCI / CCMNI modem integration", (
        "drivers/misc/mediatek/eccci", "drivers/misc/mediatek/ccmni",
    ), (
        "drivers/misc/mediatek/eccci", "drivers/misc/mediatek/ccmni",
    )),
    ("connectivity", "MT6768 Connac1 Wi-Fi and Bluetooth transport", (
        "drivers/misc/mediatek/connectivity", "drivers/misc/mediatek/connectivity/btif",
    ), (
        "drivers/misc/mediatek/connectivity", "drivers/misc/mediatek/connectivity/btif",
    )),
    ("boot-diagnostics", "watchdog, boot reason and persistent crash logs", (
        "drivers/watchdog/mediatek", "drivers/misc/mediatek/ram_console", "drivers/misc/mediatek/boot_reason",
    ), (
        "drivers/watchdog/mediatek", "drivers/misc/mediatek/ram_console", "drivers/misc/mediatek/boot_reason",
    )),
)


def git_revision(tree: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(tree), "rev-parse", "HEAD"], text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def present(tree: Path, alternatives: tuple[str, ...]) -> list[str]:
    return [item for item in alternatives if (tree / item).exists()]


def present_in(trees: tuple[tuple[str, Path], ...], alternatives: tuple[str, ...]) -> list[str]:
    matches = []
    for name, tree in trees:
        if not tree.is_dir():
            continue
        matches.extend(f"{name}:{item}" for item in present(tree, alternatives))
    return matches


def inventory(stock: Path, base: Path, modules: Path | None = None) -> dict:
    stock = stock.resolve()
    base = base.resolve()
    modules = modules.resolve() if modules else None
    if not stock.is_dir() or not base.is_dir() or modules is not None and not modules.is_dir():
        raise ValueError("provided source arguments must be source directories")

    items = []
    targets = (("kernel-6.6", base),) + (("kernel-modules-6.6", modules),) if modules else (("kernel-6.6", base),)
    for name, purpose, source_paths, target_paths in COMPONENTS:
        source = present(stock, source_paths)
        target = present_in(targets, target_paths)
        items.append({
            "component": name,
            "purpose": purpose,
            "a31_source_paths": source,
            "base_paths_with_same_name": target,
            "state": "requires-port" if source and not target else
                     "needs-api-review" if source and target else
                     "source-not-found",
        })

    required = [item for item in items if item["state"] == "requires-port"]
    return {
        "schema": 1,
        "mode": "read-only-preflight",
        "a31_stock": {"path": str(stock), "revision": git_revision(stock)},
        "kernel_66": {"path": str(base), "revision": git_revision(base)},
        "kernel_modules": {"path": str(modules), "revision": git_revision(modules)} if modules else None,
        "components": items,
        "summary": {
            "requires_port_count": len(required),
            "requires_port": [item["component"] for item in required],
            "flashable": False,
            "reason": "Inventory only. No A31 code is copied, built, packaged or flashed.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a31-stock", required=True, type=Path)
    parser.add_argument("--kernel-66", required=True, type=Path)
    parser.add_argument("--kernel-modules", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = inventory(args.a31_stock, args.kernel_66, args.kernel_modules)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

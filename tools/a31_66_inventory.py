#!/usr/bin/env python3
"""Read-only A31 4.14-to-6.6 bring-up inventory.

A generic 6.6 Image is not an A31 kernel. This reports A31 board components
which must be ported and reviewed before any image may be packaged or flashed.
"""
from __future__ import annotations
import argparse
import json
import subprocess
from pathlib import Path

COMPONENTS = (
    ("board-device-tree", "A31 board DTS/DTSI and DTBO", (
        "arch/arm64/boot/dts/mediatek/a31",
        "arch/arm64/boot/dts/mediatek/k68v1_64_titan.dts",
    )),
    ("display", "Samsung smcdsd / EA8076 panel", (
        "drivers/misc/mediatek/lcm/smcdsd_panel",
        "drivers/gpu/drm/panel/smcdsd_panel",
    )),
    ("touch", "Imagis IST40xx touchscreen", (
        "drivers/input/touchscreen/ist40xx",
        "drivers/input/touchscreen/imagis",
    )),
    ("power-usb", "S2MU106 PMIC, charger, fuel gauge, MUIC and USB-PD", (
        "drivers/mfd/slsi/s2mu106",
        "drivers/battery/charger/s2mu106_charger",
        "drivers/battery/fuelgauge/s2mu106_fuelgauge",
        "drivers/muic/slsi/s2mu106",
        "drivers/usb/typec/slsi/s2mu106",
    )),
    ("storage-crypto", "MT6768 eMMC and Samsung data encryption", (
        "drivers/mmc/host/mediatek", "security/sdp",
    )),
    ("modem", "MediaTek CCCI / CCMNI", (
        "drivers/misc/mediatek/eccci", "drivers/misc/mediatek/ccmni",
    )),
    ("connectivity", "MT6768 Connac1 Wi-Fi and Bluetooth transport", (
        "drivers/misc/mediatek/connectivity",
        "drivers/misc/mediatek/connectivity/btif",
    )),
    ("boot-diagnostics", "watchdog, boot reason and persistent crash logs", (
        "drivers/watchdog/mediatek", "drivers/misc/mediatek/ram_console",
        "drivers/misc/mediatek/boot_reason",
    )),
)

def revision(tree: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(tree), "rev-parse", "HEAD"], text=True,
            stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None

def found(tree: Path, alternatives: tuple[str, ...]) -> list[str]:
    return [path for path in alternatives if (tree / path).exists()]

def inventory(a31: Path, base: Path) -> dict:
    a31, base = a31.resolve(), base.resolve()
    if not a31.is_dir() or not base.is_dir():
        raise ValueError("both source arguments must be directories")
    components = []
    for name, purpose, paths in COMPONENTS:
        source, target = found(a31, paths), found(base, paths)
        state = "requires-port" if source and not target else (
            "needs-api-review" if source else "source-not-found")
        components.append({"component": name, "purpose": purpose,
                           "a31_source_paths": source,
                           "base_paths_with_same_name": target, "state": state})
    needed = [x["component"] for x in components if x["state"] == "requires-port"]
    return {"schema": 1, "mode": "read-only-preflight",
            "a31_stock": {"path": str(a31), "revision": revision(a31)},
            "kernel_66": {"path": str(base), "revision": revision(base)},
            "components": components,
            "summary": {"requires_port_count": len(needed), "requires_port": needed,
                        "flashable": False,
                        "reason": "No A31 code is copied, built, packaged or flashed."}}

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a31-stock", type=Path, required=True)
    parser.add_argument("--kernel-66", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = inventory(args.a31_stock, args.kernel_66)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Verify that the MT6768 6.6 source bundle is available for A31 bring-up."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


REQUIREMENTS = {
    "kernel_modules": (
        "kernel/configs/mt6768_overlay.config",
        "arch/arm64/boot/dts/mediatek/mt6768.dts",
        "drivers/pinctrl/mediatek/pinctrl-mt6768.c",
        "drivers/clk/mediatek/clk-mt6768.c",
        "drivers/mmc/host/mtk-mmc.c",
        "drivers/soc/mediatek/mtk-scpsys-mt6768.c",
        "sound/soc/mediatek/mt6768/mt6768-afe-pcm.c",
    ),
    "connectivity": (
        "wlan/core/gen4m/Kbuild.6768",
        "wlan/core/gen4m/build/connac1x/6768/BUILD.bazel",
        "wlan/core/gen4m/os/linux/plat/mt6768/plat_priv.c",
        "bt/mt66xx/Kbuild",
        "fmradio/Build/mt6631/Kbuild",
    ),
}

OVERLAY_OPTIONS = (
    "CONFIG_PINCTRL_MT6768=m",
    "CONFIG_MTK_COMBO_CHIP_CONSYS_6768=y",
    "CONFIG_COMMON_CLK_MT6768=m",
    "CONFIG_SND_SOC_MT6768=m",
    "CONFIG_SND_SOC_MT6768_MT6358=m",
)


def revision(tree: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(tree), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def inspect(name: str, tree: Path) -> dict:
    required = REQUIREMENTS[name]
    present = [path for path in required if (tree / path).is_file()]
    missing = [path for path in required if path not in present]
    result = {
        "path": str(tree.resolve()),
        "revision": revision(tree),
        "required": list(required),
        "present": present,
        "missing": missing,
        "ready": tree.is_dir() and not missing,
    }
    if name == "kernel_modules":
        overlay = tree / "kernel/configs/mt6768_overlay.config"
        content = overlay.read_text() if overlay.is_file() else ""
        option_missing = [option for option in OVERLAY_OPTIONS if option not in content.splitlines()]
        result["overlay_required"] = list(OVERLAY_OPTIONS)
        result["overlay_missing"] = option_missing
        result["ready"] = result["ready"] and not option_missing
    return result


def bundle(kernel_modules: Path, connectivity: Path) -> dict:
    components = {
        "kernel_modules": inspect("kernel_modules", kernel_modules),
        "connectivity": inspect("connectivity", connectivity),
    }
    ready = all(component["ready"] for component in components.values())
    return {
        "schema": 1,
        "mode": "source-bundle-preflight",
        "components": components,
        "source_bundle_ready": ready,
        "flashable": False,
        "reason": "The bundle supplies MT6768 module sources only. A31 DTS, PMIC, display and boot integration still require a reviewed port.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel-modules", required=True, type=Path)
    parser.add_argument("--connectivity", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = bundle(args.kernel_modules, args.connectivity)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"source_bundle_ready": report["source_bundle_ready"], "flashable": False}, sort_keys=True))
    return 0 if report["source_bundle_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

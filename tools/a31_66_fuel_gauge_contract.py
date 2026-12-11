#!/usr/bin/env python3
"""Audit A31 S2MU106 fuel-gauge prerequisites against the 6.6 sources."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

SOURCE = "drivers/battery/fuelgauge/s2mu106_fuelgauge/s2mu106_fuelgauge.c"
HEADER = "drivers/battery/fuelgauge/s2mu106_fuelgauge/s2mu106_fuelgauge.h"
REQUIRED_STOCK_TOKENS = (
    "struct power_supply_desc",
    "POWER_SUPPLY_EXT_PROP_FUELGAUGE_RESET",
    "sec_charging_common.h",
    "linux/mfd/slsi/s2mu106/s2mu106.h",
)
REQUIRED_66_API = "include/linux/power_supply.h"


def audit(stock: Path, kernel_66: Path, modules: Path) -> dict:
    source = stock / SOURCE
    header = stock / HEADER
    api = kernel_66 / REQUIRED_66_API
    if not source.is_file() or not header.is_file() or not api.is_file() or not modules.is_dir():
        raise ValueError("stock fuel-gauge source/header, 6.6 power-supply header and module tree are required")
    driver_text = source.read_text(encoding="utf-8")
    text = driver_text + "\n" + header.read_text(encoding="utf-8")
    api_text = api.read_text(encoding="utf-8")
    stock_tokens = {token: token in text for token in REQUIRED_STOCK_TOKENS}
    return {
        "schema": 2,
        "mode": "read-only-fuel-gauge-contract",
        "stock_source": str(source.resolve()),
        "stock_header": str(header.resolve()),
        "power_supply_api": str(api.resolve()),
        "stock_tokens": stock_tokens,
        "stock_binding": {
            "compatible": "samsung,s2mu106-fuelgauge"
            if '"samsung,s2mu106-fuelgauge"' in driver_text
            else None,
            "registers_i2c_driver": "i2c_add_driver(&s2mu106_fuelgauge_driver)" in driver_text,
            "uses_bound_i2c_client": "fuelgauge->i2c = client;" in driver_text,
            "uses_legacy_probe_signature": "const struct i2c_device_id *id)" in driver_text,
            "uses_legacy_remove_signature": "static int s2mu106_fuelgauge_remove(" in driver_text,
        },
        "power_supply_desc_available": "struct power_supply_desc" in api_text,
        "target_s2mu106_header_present": (modules / "include/linux/ssdev_in_mtk/mfd/samsung/s2mu106.h").is_file(),
        "summary": {
            "requires_vendor_extension_port": stock_tokens["POWER_SUPPLY_EXT_PROP_FUELGAUGE_RESET"],
            "requires_samsung_charging_layer": stock_tokens["sec_charging_common.h"],
            "requires_s2mu106_mfd_port": stock_tokens["linux/mfd/slsi/s2mu106/s2mu106.h"],
            "base_power_supply_api_available": "struct power_supply_desc" in api_text,
            "flashable": False,
            "reason": "API contract only. It does not compile or copy the A31 fuel-gauge driver.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a31-stock", required=True, type=Path)
    parser.add_argument("--kernel-66", required=True, type=Path)
    parser.add_argument("--kernel-modules", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    report = audit(args.a31_stock, args.kernel_66, args.kernel_modules)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


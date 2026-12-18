"""Opt the A315F DT into the stock first-stage platform name only."""
import json
from pathlib import Path
from a31_66_msdc_top_ownership import parse, require, cells

HOST = "/mmc@11230000"
FLAG = "samsung,a31-stock-bootdevice-name"


def check(before, after, config, evidence):
    require(evidence["target"] == "SM-A315F", "profile")
    for name in ("stock", "working_reference"):
        p = evidence[name]
        require(p["fstab_uses_bootdevice"] and p["kernel_modules_in_ramdisk"] == 0,
                "reference assumptions changed")
    for symbol in ("BLOCK EFI_PARTITION MMC MMC_BLOCK MMC_A31_MT6768 BLK_DEV_DM "
                   "DM_VERITY EXT4_FS EROFS_FS F2FS_FS BLK_DEV_INITRD RD_GZIP "
                   "COMMON_CLK_A31_MT6768 PINCTRL_A31_MT6768 MTK_PMIC_WRAP").split():
        require("CONFIG_" + symbol + "=y" in config.splitlines(), symbol)
    root, host = before["/"], before[HOST]
    require(root["model"] == b"Samsung Galaxy A31\0" and
            root["compatible"] == b"mediatek,MT6768\0", "board mismatch")
    require(host["compatible"] == b"mediatek,mt6768-mmc\0" and
            host["reg"][:16] == cells(0, 0x11230000, 0, 0x10000) and
            host["bus-width"] == cells(8) and host["non-removable"] == b"" and
            host["status"] == b"okay\0", "eMMC mismatch")
    require(not any(FLAG in node for node in before.values()), "existing opt-in")
    expected = {**before, "/": {**root, "compatible": b"samsung,a31\0" + root["compatible"]},
                HOST: {**host, FLAG: b""}}
    require(after == expected, "unexpected bootdevice delta")


if __name__ == "__main__":
    base = Path("reports/mt6768-a315f-boot-composed.dtb")
    out = Path("reports/mt6768-a315f-first-stage.dtb")
    check(parse(base.read_bytes())[0], parse(out.read_bytes())[0],
          Path("reports/a31-gki-integration.config").read_text(),
          json.loads(Path("sources/a31-6.6-first-stage-ramdisk-evidence.json").read_text()))

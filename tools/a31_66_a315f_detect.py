"""Derive an A315F-only removable SD variant from the composed boot DTB."""
import json
import subprocess
from pathlib import Path
from a31_66_msdc_top_ownership import parse, cells, require

SD = "/mmc@11240000"
PIO = "/pinctrl"
STATE = PIO + "/mmc1default"


def verify(before, after, report):
    require(report["working_dtb_sha256"] ==
            "2a88fdfa13115db811595b52a35669f072f9944cbfabd1450a6835edc6285df8",
            "working DT changed")
    require(report["changed_property"] == SD + "/cd-gpios" and
            report["before_gpio"] == 9 and report["after_gpio"] ==
            report["candidate_pinctrl_gpio"] == 18, "card detect evidence changed")
    pio = before[PIO]
    require(pio["compatible"] == b"mediatek,mt6768-pinctrl\0" and
            pio["#gpio-cells"] == cells(2), "GPIO provider")
    require(before[SD]["pinctrl-0"] == before[STATE]["phandle"], "default state")
    pins = before[STATE + "/pins_insert"]
    require(pins["pinmux"] == cells(18 << 8) and pins.get("input-enable") == b"",
            "insertion pin is not GPIO18 input")
    prefix = pio["phandle"]
    require(before[SD]["cd-gpios"] == prefix + cells(9, 0), "base card detect")
    expected = {**before, SD: {**before[SD], "cd-gpios": prefix + cells(18, 0)}}
    require(after == expected, "unexpected A315F property changes")


if __name__ == "__main__":
    base = Path("reports/mt6768-a31-boot-composed.dtb")
    out = Path("reports/mt6768-a315f-boot-composed.dtb")
    evidence = json.loads(Path("reports/a31-6.6-board-storage-v2-local.json").read_text())
    before, _ = parse(base.read_bytes())
    out.write_bytes(base.read_bytes())
    handle = int.from_bytes(before[PIO]["phandle"], "big")
    subprocess.run(["fdtput", "-t", "u", str(out), SD, "cd-gpios",
                    str(handle), "18", "0"], check=True)
    after, _ = parse(out.read_bytes())
    verify(before, after, evidence)
    print("A315F GPIO18 active high, only cd-gpios changed")

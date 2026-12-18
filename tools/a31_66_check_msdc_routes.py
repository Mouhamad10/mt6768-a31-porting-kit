"""Check both MSDC hosts against A315F stock and working IRQ evidence."""
import json
from pathlib import Path
from a31_66_msdc_top_ownership import parse, cells, require


def check(base, final, evidence):
    irq = "/intpol-controller@0"
    stock = evidence["stock_and_working"]
    provider = final[irq]
    require(provider == base[irq] and provider["compatible"] == b"mediatek,mt6577-sysirq\0",
            "changed SYSIRQ controller")
    require(provider["#interrupt-cells"] == cells(3) and
            provider["reg"] == cells(*stock["sysirq_register_cells"]), "SYSIRQ geometry")
    require(final["/"]["interrupt-parent"] == base["/"]["interrupt-parent"] ==
            provider["interrupt-parent"] == final["/interrupt-controller"]["phandle"],
            "global interrupt route changed")
    result = {}
    for i, path in enumerate(("/mmc@11230000", "/mmc@11240000")):
        key = f"mmc{i}_irq"
        old, new = base[path], final[path]
        require(old["interrupts"] == cells(*evidence["candidate"][key]) and
                "interrupt-parent" not in old, "unexpected source IRQ")
        require(new["interrupt-parent"] == provider["phandle"] and
                new["interrupts"] == cells(*stock[key]) and
                "interrupts-extended" not in new, "wrong MSDC route")
        require(new["compatible"] == b"mediatek,mt6768-mmc\0" and
                new["status"] == b"okay\0", "host disabled")
        result[path] = stock[key]
    return result


if __name__ == "__main__":
    def read(stage):
        return parse(Path(f"reports/mt6768-a31-{stage}-composed.dtb").read_bytes())[0]
    evidence = json.loads(Path("sources/a31-6.6-current-msdc-irq-evidence.json").read_text())
    base = read("pmic")
    for stage in ("storage", "boot"):
        print(json.dumps(check(base, read(stage), evidence)))

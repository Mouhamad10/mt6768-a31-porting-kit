"""Check A31 storage supplies and state ownership in both composed trees."""
from pathlib import Path
from a31_66_msdc_top_ownership import parse, require, cells

REG = "/pwrap@1000d000/mt6358-pmic/mt6358regulator/"
SD = "/mmc@11240000"
EMMC = "/mmc@11230000"


def check(base, tree):
    def target(nodes, path, key, expected):
        value = nodes[path][key]
        require(len(value) == 4 and value not in (cells(0), cells(0xffffffff)), key)
        require([p for p, n in nodes.items() if n.get("phandle") == value] == [expected],
                f"{path} {key} must reference {expected}")
        require(nodes[expected].get("status", b"okay\0") == b"okay\0", expected)

    target(base, SD, "vmmc-supply", REG + "VMCH_EINT_LOW")
    for path, key, rail in [(SD, "vmmc-supply", "ldo_vmch"),
                            (SD, "vqmmc-supply", "ldo_vmc"),
                            (EMMC, "vmmc-supply", "ldo_vemc")]:
        target(tree, path, key, REG + rail)
        require(tree[REG + rail] == base[REG + rail], "regulator changed")
    for index, path in enumerate((EMMC, SD)):
        require(tree[path]["pinctrl-names"] == b"default\0state_uhs\0pull_down\0", path)
        for i, suffix in enumerate(("default", "@0", "@1")):
            target(tree, path, f"pinctrl-{i}", f"/pinctrl/mmc{index}{suffix}")


if __name__ == "__main__":
    def read(stage):
        return parse(Path(f"reports/mt6768-a31-{stage}-composed.dtb").read_bytes())[0]
    for stage in ("storage", "boot"):
        check(read("pmic"), read(stage))
        print(stage, "VEMC VMCH VMC and six pinctrl state references verified")

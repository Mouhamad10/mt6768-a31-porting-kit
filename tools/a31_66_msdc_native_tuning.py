#!/usr/bin/env python3
"""Port verified MT6768 MSDC FIFO and AXI tuning into ACK; keep probe disabled."""
import argparse
import hashlib
import json
import re
from pathlib import Path

PINS = (
    "5e2eaaeee4ffcb0e766b7ef5a60c99b2db4dc7728144478cf9e6c3a70c7dfa7a",
    "b6649aea1555b4e405098fb05e9b398173475550b6af1f6d968236a7dda4d94e",
    "055b39abaf474496866488409546947d0a1d35a7cac95261c10900ce8a7ad482",
    "921fda93b30a61184d0af63e6cca8e0c41900fe0d580d96b475ba00c7986313f",
)

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def replace(s, old, new):
    require(s.count(old) == 1, "unexpected anchor: " + old)
    return s.replace(old, new)

def macro(s, name):
    m = re.search(r"(?m)^#define[ \t]+" + re.escape(name) + r"[ \t]+([^\n]+)", s)
    require(m is not None, "missing macro " + name)
    return re.sub(r"\s+", "", m[1].split("/*", 1)[0]).lower()

def number(s, name):
    v = macro(s, name).strip("()")
    require(bool(re.fullmatch(r"0x[0-9a-f]+|\d+", v)), "not numeric " + name)
    return int(v, 0)

def mask(s, name):
    v = macro(s, name).strip("()")
    m = re.fullmatch(r"(0x[0-9a-f]+|\d+)<<(\d+)", v)
    require(m is not None, "unexpected mask " + name)
    return int(m[1], 0) << int(m[2])

HELPER = """static void a31_msdc_tune_bus(struct msdc_host *host)
{
	u32 val;

	sdr_get_field(host->base + EMMC50_CFG2, EMMC50_CFG2_AXI_SET_LEN, &val);
	if (!val)
		sdr_set_bits(host->base + MSDC_PATCH_BIT1, MSDC_PB1_ENABLE_SINGLE_BURST);
	else
		sdr_clr_bits(host->base + MSDC_PATCH_BIT1, MSDC_PB1_ENABLE_SINGLE_BURST);
	sdr_set_field(host->base + MSDC_PATCH_BIT2, MSDC_PB2_POP_EN_CNT, 8);
}
"""

def generate(raw):
    require(tuple(hashlib.sha256(x).hexdigest() for x in raw) == PINS, "unpinned input")
    native, donor, header, stock = [x.decode() for x in raw]
    for name, expected in (("EMMC50_CFG2", 0x21c), ("MSDC_PATCH_BIT1", 0xb4),
                           ("MSDC_PATCH_BIT2", 0xb8), ("MSDC_PAD_TUNE0", 0xf0),
                           ("SDC_FIFO_CFG", 0x228)):
        require(number(header, name) == number(stock, "OFFSET_" + name) == expected,
                "register mismatch " + name)
    for d, s, expected in (
        ("EMMC50_CFG2_AXI_SET_LEN","MSDC_EMMC50_CFG2_AXI_SET_LEN",0xf000000),
        ("MSDC_PB1_ENABLE_SINGLE_BURST","MSDC_PB1_SINGLE_BURST",0x10000),
        ("MSDC_PB2_POP_EN_CNT","MSDC_PB2_POPENCNT",0xf00000),
        ("MSDC_PATCH_BIT1_STOP_DLY","MSDC_PB1_STOP_DLY_SEL",0xf00)):
        require(mask(header,d) == mask(stock,s) == expected, "mask mismatch " + d)
    body, = re.findall(r"static const struct mtk_mmc_compatible mt6768_compat = \{(.*?)\n\};", donor, re.S)
    fields = dict(re.findall(r"\.(\w+)\s*=\s*(\w+),", body))
    expected = dict(clk_div_bits="12", recheck_sdio_irq="false", hs400_tune="false",
                    pad_tune_reg="MSDC_PAD_TUNE0", async_fifo="true", data_tune="true",
                    busy_check="true", enhance_rx="true", support_64g="true",
                    stop_cnt="3", pop_cnt="8", need_gate_cg="true", set_type="MSDC_CLK_SET_V1",
                    new_tx_ver="0", new_rx_ver="0")
    require(all(fields.get(k)==v for k,v in expected.items()),"unreviewed donor descriptor")
    require(re.search(r"\.stop_clk_set\s*=\s*\{\s*\.enable = 1,",body) is not None,"stop clock disabled")
    require(re.search(r"\.infra_check\s*=\s*\{\s*\.enable = false,",body) is not None,"infra check mismatch")
    # Native stop-clock logic already sets STOP_DLY=3 and clears FIFO bits.
    require("MSDC_PATCH_BIT1_STOP_DLY, 3);" in native, "native stop-clock delay mismatch")
    require("clk_disable_unprepare(host->src_clk_cg);" in native, "native clock gate mismatch")
    require("sdr_set_field(host->base + MSDC_PATCH_BIT2, MSDC_PB2_POP_EN_CNT," in donor, "missing donor pop setup")
    require("EMMC50_CFG2_AXI_SET_LEN, &val);" in donor, "missing donor AXI setup")
    native = replace(native, "#define EMMC50_CFG3      0x220", "#define EMMC50_CFG2      0x21c\n#define EMMC50_CFG3      0x220")
    native = replace(native, "#define MSDC_PATCH_BIT1_STOP_DLY  GENMASK(11, 8)", "#define MSDC_PB1_ENABLE_SINGLE_BURST BIT(16)\n#define MSDC_PATCH_BIT1_STOP_DLY  GENMASK(11, 8)")
    native = replace(native, "#define MSDC_PB2_SUPPORT_64G", "#define MSDC_PB2_POP_EN_CNT       GENMASK(23, 20)\n#define MSDC_PB2_SUPPORT_64G")
    native = replace(native, "#define EMMC50_CFG3_OUTS_WR", "#define EMMC50_CFG2_AXI_SET_LEN   GENMASK(27, 24)\n#define EMMC50_CFG3_OUTS_WR")
    native = replace(native, "\tbool use_internal_cd;\n};", "\tbool use_internal_cd;\n\tbool a31_mt6768_bus_tuning;\n};")
    desc = "static const struct mtk_mmc_compatible mt6768_compat = {\n"
    desc += "".join("\t." + k + " = " + expected[k] + ",\n" for k in (
        "clk_div_bits","recheck_sdio_irq","hs400_tune","pad_tune_reg","async_fifo",
        "data_tune","busy_check","enhance_rx","support_64g"))
    desc += "\t.stop_clk_fix = true,\n\t.a31_mt6768_bus_tuning = true,\n};\n\n"
    native = replace(native, "static const struct of_device_id msdc_of_ids[] = {",
                     desc + 'static const struct of_device_id msdc_of_ids[] = {\n\t{ .compatible = "mediatek,mt6768-mmc", .data = &mt6768_compat},')
    native = replace(native, "static void msdc_init_hw(struct msdc_host *host)\n{", HELPER + "\nstatic void msdc_init_hw(struct msdc_host *host)\n{")
    anchor = "\twritel(0xffff4089, host->base + MSDC_PATCH_BIT1);"
    native = replace(native, anchor, anchor + "\n\tif (host->dev_comp->a31_mt6768_bus_tuning)\n\t\ta31_msdc_tune_bus(host);")
    # Explicitly refuse hardware activation until A31 DT, PWRAP, clocks
    # and DMA/crypto compatibility have been verified.
    native = replace(native, "\t/* Allocate MMC host for this device */",
        '\tif (of_device_get_match_data(&pdev->dev) == &mt6768_compat)\n'
        '\t\treturn dev_err_probe(&pdev->dev, -ENODEV,\n'
        '\t\t\t"MT6768 candidate: board runtime validation pending\\n");\n\n'
        '\t/* Allocate MMC host for this device */')
    return native

def test_source():
    return r'''#include <stdint.h>
#include <assert.h>
#include <stdio.h>
typedef uint32_t u32;
#define EMMC50_CFG2 0x21c
#define MSDC_PATCH_BIT1 0xb4
#define MSDC_PATCH_BIT2 0xb8
#define EMMC50_CFG2_AXI_SET_LEN 0x0f000000u
#define MSDC_PB1_ENABLE_SINGLE_BURST 0x10000u
#define MSDC_PB2_POP_EN_CNT 0x00f00000u
struct msdc_host { unsigned char *base; };
static void sdr_get_field(void *p,u32 m,u32 *v) { *v=(*(u32*)p&m)>>__builtin_ctz(m); }
static void sdr_set_bits(void *p,u32 m) { *(u32*)p |= m; }
static void sdr_clr_bits(void *p,u32 m) { *(u32*)p &= ~m; }
static void sdr_set_field(void *p,u32 m,u32 v) { *(u32*)p=(*(u32*)p&~m)|(v<<__builtin_ctz(m)); }
''' + HELPER + r'''
int main(void) {
    u32 regs[0x400/4];
    struct msdc_host h={ (unsigned char*)regs };
    const u32 seeds[]={0,0xffffffffu,0x5a5a5a5au,0xa5a5a5a5u};
    for (u32 len=0;len<16;len++) for (unsigned int k=0;k<4;k++) {
        for (unsigned int i=0;i<sizeof(regs)/sizeof(regs[0]);i++) regs[i]=seeds[k];
        regs[EMMC50_CFG2/4]=(seeds[k]&~EMMC50_CFG2_AXI_SET_LEN)|(len<<24);
        u32 old=regs[EMMC50_CFG2/4];
        a31_msdc_tune_bus(&h);
        assert(regs[EMMC50_CFG2/4]==old);
        for (unsigned int i=0;i<sizeof(regs)/sizeof(regs[0]);i++) {
            if(i==EMMC50_CFG2/4) continue;
            u32 expected=seeds[k];
            if(i==MSDC_PATCH_BIT1/4) expected=(expected&~0x10000u)|(len?0:0x10000u);
            if(i==MSDC_PATCH_BIT2/4) expected=(expected&~0x00f00000u)|0x00800000u;
            assert(regs[i]==expected);
        }
    }
    puts("PASS: 64 MT6768 AXI/FIFO register model cases");
}
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("native","donor","header","stock","output","test","report"):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    result=generate([getattr(a,k).read_bytes() for k in ("native","donor","header","stock")])
    a.output.write_text(result)
    a.test.write_text(test_source())
    a.report.write_text(json.dumps({"input_sha256":PINS,"descriptor":"mediatek,mt6768-mmc",
        "stop_count":3,"pop_count":8,"axi_burst_policy":"single when AXI_SET_LEN=0",
        "probe_blocked":True,"hardware_verified":False,"flashable":False},indent=2)+"\n")

if __name__=="__main__":
    main()

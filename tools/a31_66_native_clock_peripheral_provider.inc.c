/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Append to the verified peripheral gate translation unit.
 * The donor and candidate DT agree on these provider names and first
 * register windows. CAM/GCE have overlapping DT nodes: deliberately do
 * not expose a probe for them until resource ownership is established.
 * No initcall. Power-domain and clock parent semantics remain unverified.
 */
#include <linux/bitmap.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include "clk-mtk.h"

struct a31_peripheral_desc {
	struct mtk_clk_desc native;
	resource_size_t base;
};

#define A31_DESC(table, addr, count)					\
	static const struct a31_peripheral_desc a31_##table##_desc = {	\
		.native = { .clks = table##_clks,				\
			    .num_clks = ARRAY_SIZE(table##_clks) },	\
		.base = addr,						\
	};								\
	static_assert(ARRAY_SIZE(table##_clks) == count)

A31_DESC(peri, 0x10003000, CLK_PERI_NR_CLK);
A31_DESC(audio, 0x11220000, CLK_AUDIO_NR_CLK);
A31_DESC(mipi0a, 0x11c10000, CLK_MIPI0A_NR_CLK);
A31_DESC(mipi0b, 0x11c11000, CLK_MIPI0B_NR_CLK);
A31_DESC(mipi1a, 0x11c12000, CLK_MIPI1A_NR_CLK);
A31_DESC(mipi1b, 0x11c13000, CLK_MIPI1B_NR_CLK);
A31_DESC(mipi2a, 0x11c14000, CLK_MIPI2A_NR_CLK);
A31_DESC(mipi2b, 0x11c15000, CLK_MIPI2B_NR_CLK);
A31_DESC(mfgcfg, 0x13000000, CLK_MFGCFG_NR_CLK);
A31_DESC(mm, 0x14000000, CLK_MM_NR_CLK);
A31_DESC(img, 0x15020000, CLK_IMG_NR_CLK);
A31_DESC(vdec, 0x16000000, CLK_VDEC_NR_CLK);
A31_DESC(venc, 0x17000000, CLK_VENC_NR_CLK);

#define A31_MATCH(compat, table) { .compatible = compat, .data = &a31_##table##_desc.native }
static const struct of_device_id a31_peripheral_match[] = {
	A31_MATCH("mediatek,pericfg", peri),
	A31_MATCH("mediatek,audio", audio),
	A31_MATCH("mediatek,mipi_rx_ana_csi0a", mipi0a),
	A31_MATCH("mediatek,mipi_rx_ana_csi0b", mipi0b),
	A31_MATCH("mediatek,mipi_rx_ana_csi1a", mipi1a),
	A31_MATCH("mediatek,mipi_rx_ana_csi1b", mipi1b),
	A31_MATCH("mediatek,mipi_rx_ana_csi2a", mipi2a),
	A31_MATCH("mediatek,mipi_rx_ana_csi2b", mipi2b),
	A31_MATCH("mediatek,mfgcfg", mfgcfg),
	A31_MATCH("mediatek,mmsys_config", mm),
	A31_MATCH("mediatek,mt6768-imgsys", img),
	A31_MATCH("mediatek,vdec_gcon", vdec),
	A31_MATCH("mediatek,venc_gcon", venc),
	{ }
};

static int a31_peripheral_probe(struct platform_device *pdev)
{
	const struct mtk_clk_desc *native = device_get_match_data(&pdev->dev);
	const struct a31_peripheral_desc *desc;
	struct device_node *np = pdev->dev.of_node;
	struct resource *r = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	DECLARE_BITMAP(seen, 32) = { 0 };
	unsigned int i;
	u32 cells;

	if (!of_machine_is_compatible("samsung,a31") || !np || !native ||
	    !of_device_is_compatible(np, "syscon"))
		return -ENODEV;
	desc = container_of(native, struct a31_peripheral_desc, native);
	if (!r || r->start != desc->base || resource_size(r) != 0x1000 ||
	    of_property_read_u32(np, "#clock-cells", &cells) || cells != 1 ||
	    !native->num_clks || native->num_clks > 32)
		return -EINVAL;
	for (i = 0; i < native->num_clks; i++) {
		const struct mtk_gate *g = &native->clks[i];

		if (g->id < 0 || g->id >= native->num_clks ||
		    test_and_set_bit(g->id, seen) || g->shift < 0 ||
		    g->shift >= 32 || !g->regs ||
		    g->regs->sta_ofs > 0xffc || g->regs->set_ofs > 0xffc ||
		    g->regs->clr_ofs > 0xffc)
			return -EINVAL;
	}
	if (!bitmap_full(seen, native->num_clks))
		return -EINVAL;

	return mtk_clk_simple_probe(pdev);
}

static struct platform_driver a31_peripheral_driver __used = {
	.probe = a31_peripheral_probe,
	.remove_new = mtk_clk_simple_remove,
	.driver = {
		.name = "a31-mt6768-peripheral-clock-candidate",
		.of_match_table = a31_peripheral_match,
	},
};

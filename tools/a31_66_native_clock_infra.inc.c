/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Append to the verified native clock candidate translation unit.
 * No initcall: MT6768 TOP/APMIXED parent clocks and board identity are
 * still incomplete. Do not register this driver yet.
 */
#include <linux/bitmap.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/module.h>

static const struct mtk_clk_desc a31_infra_desc = {
	.clks = ifr_clks,
	.num_clks = ARRAY_SIZE(ifr_clks),
};

static int a31_infra_probe(struct platform_device *pdev)
{
	struct device_node *np = pdev->dev.of_node;
	struct resource *res;
	u32 cells;
	unsigned int i;
	DECLARE_BITMAP(ids, CLK_IFR_NR_CLK) = { 0 };

	/* Require explicit board identity in the final A31 DT. The current
	 * donor-derived root has not passed this gate. */
	if (!of_machine_is_compatible("samsung,a31") || !np ||
	    !of_device_is_compatible(np, "mediatek,infracfg_ao") ||
	    !of_device_is_compatible(np, "syscon"))
		return -ENODEV;

	res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!res || res->start != 0x10001000 ||
	    resource_size(res) != 0x1000 ||
	    of_property_read_u32(np, "#clock-cells", &cells) || cells != 1)
		return -EINVAL;

	BUILD_BUG_ON(ARRAY_SIZE(ifr_clks) != CLK_IFR_NR_CLK);
	for (i = 0; i < ARRAY_SIZE(ifr_clks); i++) {
		const struct mtk_gate *g = &ifr_clks[i];

		if (g->id < 0 || g->id >= CLK_IFR_NR_CLK ||
		    test_and_set_bit(g->id, ids) ||
		    g->shift < 0 || g->shift >= 32 ||
		    g->regs->sta_ofs > resource_size(res) - sizeof(u32) ||
		    g->regs->set_ofs > resource_size(res) - sizeof(u32) ||
		    g->regs->clr_ofs > resource_size(res) - sizeof(u32))
			return -EINVAL;
	}

	if (!bitmap_full(ids, CLK_IFR_NR_CLK))
		return -EINVAL;

	/* ACK owns allocation, registration, failure unwind and provider
	 * removal. Do not copy vendor blanket clock-disable or DCM writes. */
	return mtk_clk_simple_probe(pdev);
}

static const struct of_device_id a31_infra_match[] = {
	{ .compatible = "mediatek,infracfg_ao", .data = &a31_infra_desc },
	{ }
};

static struct platform_driver a31_infra_driver __used = {
	.probe = a31_infra_probe,
	.remove_new = mtk_clk_simple_remove,
	.driver = {
		.name = "a31-mt6768-infracfg-candidate",
		.of_match_table = a31_infra_match,
	},
};

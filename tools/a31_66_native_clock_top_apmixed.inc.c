/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Append to the compiled native clock tables. No initcall.
 * Explicit onecell sizes are essential: TOP and APMIXED IDs are sparse.
 * Do not activate these providers until missing parents and runtime clock
 * semantics are verified. No legacy blanket register writes are copied.
 */
#include <linux/bitmap.h>
#include <linux/io.h>
#include <linux/sizes.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>

static DEFINE_SPINLOCK(a31_top_lock);

static int a31_clock_check_node(struct platform_device *pdev,
				const char *compat, resource_size_t base)
{
	struct device_node *np = pdev->dev.of_node;
	struct resource *r = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	u32 cells;

	if (!of_machine_is_compatible("samsung,a31") || !np ||
	    !of_device_is_compatible(np, compat) ||
	    !of_device_is_compatible(np, "syscon"))
		return -ENODEV;
	if (!r || r->start != base || resource_size(r) != SZ_4K ||
	    of_property_read_u32(np, "#clock-cells", &cells) || cells != 1)
		return -EINVAL;
	return 0;
}

#define A31_CHECK_IDS(table, size, seen) do {				\
	unsigned int j;							\
	for (j = 0; j < ARRAY_SIZE(table); j++) {				\
		int id = (table)[j].id;					\
		if (id < 0 || id >= (size) || test_and_set_bit(id, seen))	\
			return -EINVAL;					\
	}								\
} while (0)

static int a31_top_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct clk_hw_onecell_data *data;
	void __iomem *base;
	DECLARE_BITMAP(seen, CLK_TOP_NR_CLK) = { 0 };
	int ret;

	ret = a31_clock_check_node(pdev, "mediatek,topckgen", 0x10000000);
	if (ret)
		return ret;
	A31_CHECK_IDS(fixed_clks, CLK_TOP_NR_CLK, seen);
	A31_CHECK_IDS(top_divs, CLK_TOP_NR_CLK, seen);
	A31_CHECK_IDS(top_clks, CLK_TOP_NR_CLK, seen);
	A31_CHECK_IDS(top_muxes, CLK_TOP_NR_CLK, seen);
	A31_CHECK_IDS(a31_audio_composites, CLK_TOP_NR_CLK, seen);

	/* Shared with syscon: do not claim the entire resource exclusively. */
	base = devm_ioremap(dev, 0x10000000, SZ_4K);
	if (!base)
		return -ENOMEM;
	data = mtk_alloc_clk_data(CLK_TOP_NR_CLK);
	if (!data)
		return -ENOMEM;

	ret = a31_register_fixed_clks(data);
	if (ret)
		goto free_data;
	ret = a31_register_top_divs(data);
	if (ret)
		goto fixed;
	ret = a31_register_muxes(dev, dev->of_node, &a31_top_lock, data);
	if (ret)
		goto factors;
	ret = a31_register_top_clks(dev, dev->of_node, data);
	if (ret)
		goto muxes;
	ret = a31_register_audio_composites(dev, base, &a31_top_lock, data);
	if (ret)
		goto gates;
	ret = of_clk_add_hw_provider(dev->of_node, of_clk_hw_onecell_get, data);
	if (ret)
		goto composites;
	platform_set_drvdata(pdev, data);
	return 0;

composites:
	mtk_clk_unregister_composites(a31_audio_composites, ARRAY_SIZE(a31_audio_composites), data);
gates:
	mtk_clk_unregister_gates(top_clks, ARRAY_SIZE(top_clks), data);
muxes:
	mtk_clk_unregister_muxes(top_muxes, ARRAY_SIZE(top_muxes), data);
factors:
	mtk_clk_unregister_factors(top_divs, ARRAY_SIZE(top_divs), data);
fixed:
	mtk_clk_unregister_fixed_clks(fixed_clks, ARRAY_SIZE(fixed_clks), data);
free_data:
	mtk_free_clk_data(data);
	return ret;
}

static void a31_top_remove(struct platform_device *pdev)
{
	struct clk_hw_onecell_data *data = platform_get_drvdata(pdev);

	of_clk_del_provider(pdev->dev.of_node);
	mtk_clk_unregister_composites(a31_audio_composites, ARRAY_SIZE(a31_audio_composites), data);
	mtk_clk_unregister_gates(top_clks, ARRAY_SIZE(top_clks), data);
	mtk_clk_unregister_muxes(top_muxes, ARRAY_SIZE(top_muxes), data);
	mtk_clk_unregister_factors(top_divs, ARRAY_SIZE(top_divs), data);
	mtk_clk_unregister_fixed_clks(fixed_clks, ARRAY_SIZE(fixed_clks), data);
	mtk_free_clk_data(data);
}

static int a31_apmixed_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct clk_hw_onecell_data *data;
	DECLARE_BITMAP(seen, CLK_APMIXED_NR_CLK) = { 0 };
	int ret;

	ret = a31_clock_check_node(pdev, "mediatek,apmixed", 0x1000c000);
	if (ret)
		return ret;
	A31_CHECK_IDS(a31_plls, CLK_APMIXED_NR_CLK, seen);
	A31_CHECK_IDS(a31_apmixed_gates, CLK_APMIXED_NR_CLK, seen);
	data = mtk_alloc_clk_data(CLK_APMIXED_NR_CLK);
	if (!data)
		return -ENOMEM;

	ret = a31_register_plls(dev->of_node, data);
	if (ret)
		goto free_data;
	ret = a31_register_apmixed_gates(dev, dev->of_node, data);
	if (ret)
		goto plls;
	ret = of_clk_add_hw_provider(dev->of_node, of_clk_hw_onecell_get, data);
	if (ret)
		goto gates;
	platform_set_drvdata(pdev, data);
	return 0;

gates:
	mtk_clk_unregister_gates(a31_apmixed_gates, ARRAY_SIZE(a31_apmixed_gates), data);
plls:
	mtk_clk_unregister_plls(a31_plls, ARRAY_SIZE(a31_plls), data);
free_data:
	mtk_free_clk_data(data);
	return ret;
}

static void a31_apmixed_remove(struct platform_device *pdev)
{
	struct clk_hw_onecell_data *data = platform_get_drvdata(pdev);

	of_clk_del_provider(pdev->dev.of_node);
	mtk_clk_unregister_gates(a31_apmixed_gates, ARRAY_SIZE(a31_apmixed_gates), data);
	mtk_clk_unregister_plls(a31_plls, ARRAY_SIZE(a31_plls), data);
	mtk_free_clk_data(data);
}

static const struct of_device_id a31_top_match[] = {
	{ .compatible = "mediatek,topckgen" },
	{ }
};
static const struct of_device_id a31_apmixed_match[] = {
	{ .compatible = "mediatek,apmixed" },
	{ }
};

static struct platform_driver a31_top_driver __used = {
	.probe = a31_top_probe,
	.remove_new = a31_top_remove,
	.driver = {
		.name = "a31-mt6768-top-candidate",
		.of_match_table = a31_top_match,
	},
};
static struct platform_driver a31_apmixed_driver __used = {
	.probe = a31_apmixed_probe,
	.remove_new = a31_apmixed_remove,
	.driver = {
		.name = "a31-mt6768-apmixed-candidate",
		.of_match_table = a31_apmixed_match,
	},
};

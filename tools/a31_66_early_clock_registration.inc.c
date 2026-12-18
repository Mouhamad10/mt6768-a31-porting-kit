/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Optional early clock driver registration for the A31. This fragment is
 * appended to the unified native clock translation unit, after the three
 * provider definitions. Never enable unrelated peripheral/power domains
 * merely to satisfy an eMMC dependency.
 */
#include <linux/init.h>
#include <linux/of.h>
#include <linux/platform_device.h>

#ifdef CONFIG_A31_MT6768_CLOCK_BRINGUP
static struct platform_driver * const a31_early_clock_drivers[] = {
	&a31_apmixed_driver,
	&a31_top_driver,
	&a31_infra_driver,
};

static int __init a31_early_clock_init(void)
{
	struct device_node *root;
	bool ownership_reviewed;

	if (!of_machine_is_compatible("samsung,a31"))
		return 0;

	/*
	 * Shared MMIO ownership is not resolved by matching addresses alone.
	 * Require a second, explicit DT gate after that review. The current
	 * candidate DT intentionally does not contain this property.
	 */
	root = of_find_node_by_path("/");
	if (!root)
		return -ENODEV;
	ownership_reviewed = of_property_read_bool(root,
						"samsung,a31-clock-ownership-reviewed");
	of_node_put(root);
	if (!ownership_reviewed)
		return 0;

	/* platform_register_drivers unwinds previously registered drivers on
	 * registration failure. This does not imply a successful device probe.
	 */
	return platform_register_drivers(a31_early_clock_drivers,
					 ARRAY_SIZE(a31_early_clock_drivers));
}
arch_initcall(a31_early_clock_init);
#endif

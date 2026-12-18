/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Append to the generated MT6768 native EINT/pinctrl translation unit.
 * Compile-only binding to the ACK Paris probe. This file intentionally
 * provides neither an initcall nor a module registration entry point.
 */
#include <linux/of.h>
#include <linux/platform_device.h>
#include "pinctrl-paris.h"

static const struct of_device_id a31_native_pinctrl_match[] = {
	{ .compatible = "mediatek,mt6768-pinctrl", .data = &mt6768_data },
	{ }
};

static struct platform_driver a31_native_pinctrl_driver __used = {
	.probe = mtk_paris_pinctrl_probe,
	.driver = {
		.name = "mt6768-pinctrl-a31",
		.of_match_table = a31_native_pinctrl_match,
	},
};

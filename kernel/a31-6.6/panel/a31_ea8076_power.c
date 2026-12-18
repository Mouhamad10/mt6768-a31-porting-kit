// SPDX-License-Identifier: GPL-2.0
/*
 * EA8076 board power sequencing from Samsung A31 display_lcd_a31_common.dtsi.
 * Caller owns serialization, DSI LP11 transition and panel command lifecycle.
 * Reset descriptor must represent physical LCD_RST high as logical 1.
 * No automatic registration or probe.
 */
#include <linux/delay.h>
#include <linux/errno.h>
#include <linux/gpio/consumer.h>
#include <linux/module.h>
#include <linux/regulator/consumer.h>

struct a31_ea8076_power {
	struct regulator *vdd18;
	struct regulator *vdd30;
	struct gpio_desc *reset;
	bool vdd18_on;
	bool vdd30_on;
	bool reset_released;
};

int a31_ea8076_power_enable(struct a31_ea8076_power *p);
int a31_ea8076_reset_enable(struct a31_ea8076_power *p);
int a31_ea8076_power_disable(struct a31_ea8076_power *p);

static bool a31_power_valid(struct a31_ea8076_power *p)
{
	return p && !IS_ERR_OR_NULL(p->vdd18) &&
	       !IS_ERR_OR_NULL(p->vdd30) && !IS_ERR_OR_NULL(p->reset) &&
	       !gpiod_is_active_low(p->reset);
}

int a31_ea8076_power_enable(struct a31_ea8076_power *p)
{
	int ret, rollback;

	if (!a31_power_valid(p))
		return -EINVAL;
	if (p->vdd18_on || p->vdd30_on)
		return -EBUSY;

	ret = regulator_enable(p->vdd18);
	if (ret)
		return ret;
	p->vdd18_on = true;
	usleep_range(2000, 3000);
	ret = regulator_enable(p->vdd30);
	if (ret) {
		rollback = regulator_disable(p->vdd18);
		if (!rollback)
			p->vdd18_on = false;
		return ret;
	}
	p->vdd30_on = true;
	usleep_range(10000, 11000);
	return 0;
}

/* Caller must ensure the host is in LP11 before this step. */
int a31_ea8076_reset_enable(struct a31_ea8076_power *p)
{
	if (!a31_power_valid(p) || !p->vdd18_on || !p->vdd30_on)
		return -EINVAL;
	if (p->reset_released)
		return 0;

	usleep_range(1000, 1500);
	gpiod_set_value_cansleep(p->reset, 1);
	usleep_range(1000, 1500);
	gpiod_set_value_cansleep(p->reset, 0);
	usleep_range(1000, 1500);
	gpiod_set_value_cansleep(p->reset, 1);
	usleep_range(11000, 12000);
	p->reset_released = true;
	return 0;
}

int a31_ea8076_power_disable(struct a31_ea8076_power *p)
{
	int ret;

	if (!a31_power_valid(p))
		return -EINVAL;

	gpiod_set_value_cansleep(p->reset, 0);
	p->reset_released = false;
	usleep_range(10000, 11000);

	if (p->vdd30_on) {
		ret = regulator_disable(p->vdd30);
		if (ret)
			return ret;
		p->vdd30_on = false;
		usleep_range(5000, 6000);
	}
	if (p->vdd18_on) {
		ret = regulator_disable(p->vdd18);
		if (ret)
			return ret;
		p->vdd18_on = false;
		usleep_range(5000, 6000);
	}
	return 0;
}

MODULE_LICENSE("GPL");

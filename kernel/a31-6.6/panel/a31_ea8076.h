/* SPDX-License-Identifier: GPL-2.0 */
#ifndef A31_EA8076_H
#define A31_EA8076_H
#include <linux/types.h>
struct mipi_dsi_device;
struct regulator;
struct gpio_desc;
struct a31_ea8076_ops {
	int (*read_calibration)(struct mipi_dsi_device *dsi, void *ctx);
	int (*set_brightness)(struct mipi_dsi_device *dsi, void *ctx);
};

int a31_ea8076_init_commands(struct mipi_dsi_device *dsi,
			      const struct a31_ea8076_ops *ops, void *ctx);
int a31_ea8076_display_on(struct mipi_dsi_device *dsi);
int a31_ea8076_sleep(struct mipi_dsi_device *dsi);

struct a31_ea8076_backlight {
	unsigned int level;
	int temperature;
	u8 otp_normal;
	u8 otp_hbm;
	bool calibrated;
	bool transition_dimming;
	bool adaptive_control;
	bool acl_dimming;
	bool mask_active;
};

int a31_ea8076_read_otp(struct mipi_dsi_device *dsi,
			struct a31_ea8076_backlight *state);
int a31_ea8076_set_otp(struct a31_ea8076_backlight *state,
		       const u8 *otp, size_t len);
int a31_ea8076_apply_backlight(struct mipi_dsi_device *dsi,
				const struct a31_ea8076_backlight *state);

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

#endif

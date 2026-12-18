// SPDX-License-Identifier: GPL-2.0
/*
 * Samsung A31 EA8076 command transport, adapted to DRM MIPI DSI.
 * Stock command data is generated from the pinned Samsung source.
 * No automatic registration: the future panel driver must supply the board
 * power/reset and calibrated brightness/readback callbacks.
 */
#include <linux/delay.h>
#include <linux/errno.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <drm/drm_mipi_dsi.h>
#include "ea8076-command-data.h"

struct a31_ea8076_ops {
	int (*read_calibration)(struct mipi_dsi_device *dsi, void *ctx);
	int (*set_brightness)(struct mipi_dsi_device *dsi, void *ctx);
};

int a31_ea8076_init_commands(struct mipi_dsi_device *dsi,
			      const struct a31_ea8076_ops *ops, void *ctx);
int a31_ea8076_display_on(struct mipi_dsi_device *dsi);
int a31_ea8076_sleep(struct mipi_dsi_device *dsi);

static int a31_tx(struct mipi_dsi_device *dsi, const unsigned char *data,
		  size_t len)
{
	ssize_t ret;
	int retries = 2;

	if (!dsi || !data || !len)
		return -EINVAL;

	do {
		ret = mipi_dsi_dcs_write_buffer(dsi, data, len);
		if (ret >= 0)
			return 0;
	} while (--retries);

	return ret;
}

#define A31_TX(dsi, name) a31_tx(dsi, name, ARRAY_SIZE(name))

static int a31_group(struct mipi_dsi_device *dsi,
		     const struct a31_ea8076_cmd *seq, size_t count)
{
	size_t i;
	int ret;

	for (i = 0; i < count; i++) {
		ret = a31_tx(dsi, seq[i].data, seq[i].len);
		if (ret < 0)
			return ret;
		if (seq[i].delay_us)
			usleep_range(seq[i].delay_us,
				     seq[i].delay_us + (seq[i].delay_us >> 1));
	}
	return 0;
}

int a31_ea8076_init_commands(struct mipi_dsi_device *dsi,
			      const struct a31_ea8076_ops *ops, void *ctx)
{
	int ret, close_f0, close_fc;

	if (!dsi || !ops || !ops->read_calibration || !ops->set_brightness)
		return -EINVAL;

	ret = A31_TX(dsi, a31_seq_sleep_out);
	if (ret < 0)
		return ret;
	usleep_range(10000, 11000);
	ret = ops->read_calibration(dsi, ctx);
	if (ret < 0)
		return ret;

	ret = A31_TX(dsi, a31_seq_test_key_on_f0);
	if (ret < 0)
		return ret;
	ret = A31_TX(dsi, a31_seq_test_key_on_fc);
	if (ret >= 0)
		ret = a31_group(dsi, a31_lcd_seq_init_1,
				ARRAY_SIZE(a31_lcd_seq_init_1));
	if (ret >= 0)
		ret = a31_group(dsi, a31_lcd_seq_init_2,
				ARRAY_SIZE(a31_lcd_seq_init_2));
	/* Attempt both stock key-close writes even if a command failed. */
	close_f0 = A31_TX(dsi, a31_seq_test_key_off_f0);
	close_fc = A31_TX(dsi, a31_seq_test_key_off_fc);
	if (ret < 0)
		return ret;
	if (close_f0 < 0)
		return close_f0;
	if (close_fc < 0)
		return close_fc;

	ret = ops->set_brightness(dsi, ctx);
	if (ret < 0)
		return ret;
	ret = A31_TX(dsi, a31_seq_test_key_on_f0);
	if (ret < 0)
		return ret;
	ret = A31_TX(dsi, a31_seq_te_on);
	close_f0 = A31_TX(dsi, a31_seq_test_key_off_f0);
	if (ret < 0)
		return ret;
	if (close_f0 < 0)
		return close_f0;
	msleep(110);
	return 0;
}

int a31_ea8076_display_on(struct mipi_dsi_device *dsi)
{
	return A31_TX(dsi, a31_seq_display_on);
}

int a31_ea8076_sleep(struct mipi_dsi_device *dsi)
{
	int off, sleep;

	off = A31_TX(dsi, a31_seq_display_off);
	msleep(20);
	sleep = A31_TX(dsi, a31_seq_sleep_in);
	msleep(120);
	return off < 0 ? off : sleep;
}

MODULE_LICENSE("GPL");

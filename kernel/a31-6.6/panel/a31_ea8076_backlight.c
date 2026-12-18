// SPDX-License-Identifier: GPL-2.0
/*
 * EA8076 A31 backlight payload construction, using exact Samsung tables.
 * Caller serializes DSI access and supplies valid panel OTP and temperature.
 * This component does not register or enable a panel.
 */
#include <linux/errno.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/string.h>
#include <drm/drm_mipi_dsi.h>
#include "ea8076-backlight-data.h"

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

int a31_ea8076_set_otp(struct a31_ea8076_backlight *state,
		       const u8 *otp, size_t len)
{
	if (!state || !otp || len != ARRAY_SIZE(a31_seq_elvss_set) - 1)
		return -EINVAL;

	/* Stock LDI_GPARA_ELVSS_NORMAL/HBM: 7 and 8. */
	state->otp_normal = otp[7];
	state->otp_hbm = otp[8];
	state->calibrated = true;
	return 0;
}

static int a31_bl_tx(struct mipi_dsi_device *dsi, const u8 *data, size_t len)
{
	ssize_t ret;
	int retries = 2;

	do {
		ret = mipi_dsi_dcs_write_buffer(dsi, data, len);
		if (ret >= 0)
			return 0;
	} while (--retries);

	return ret;
}

#define TX(dsi, seq) a31_bl_tx(dsi, seq, ARRAY_SIZE(seq))

/*
 * The Samsung reader fetches B7 in ten-byte slices. Both ELVSS OTP
 * fields are in the first slice (offsets 7 and 8). Read exactly that
 * slice without inventing a global-parameter offset command.
 */
static int a31_read_exact(struct mipi_dsi_device *dsi, u8 cmd, u8 *buf,
			  size_t len)
{
	ssize_t ret;
	int retries = 2;

	do {
		ret = mipi_dsi_set_maximum_return_packet_size(dsi, len);
		if (ret < 0)
			continue;
		ret = mipi_dsi_dcs_read(dsi, cmd, buf, len);
		if (ret == len)
			return 0;
		if (ret >= 0)
			ret = -EIO;
	} while (--retries);

	return ret;
}

int a31_ea8076_read_otp(struct mipi_dsi_device *dsi,
			struct a31_ea8076_backlight *state)
{
	static const u8 unlock[] = { 0xf0, 0x5a, 0x5a };
	static const u8 lock[] = { 0xf0, 0xa5, 0xa5 };
	u8 id[3], otp[10];
	int ret, close;

	if (!state)
		return -EINVAL;
	state->calibrated = false;
	if (!dsi)
		return -EINVAL;

	ret = a31_read_exact(dsi, 0x04, id, sizeof(id));
	if (ret)
		return ret;
	if ((!id[0] && !id[1] && !id[2]) ||
	    (id[0] == 0xff && id[1] == 0xff && id[2] == 0xff))
		return -ENODEV;

	ret = TX(dsi, unlock);
	if (ret >= 0)
		ret = a31_read_exact(dsi, 0xb7, otp, sizeof(otp));
	close = TX(dsi, lock);
	if (ret < 0)
		return ret;
	if (close < 0)
		return close;

	state->otp_normal = otp[7];
	state->otp_hbm = otp[8];
	state->calibrated = true;
	return 0;
}


int a31_ea8076_apply_backlight(struct mipi_dsi_device *dsi,
				const struct a31_ea8076_backlight *state)
{
	static const u8 unlock[] = { 0xf0, 0x5a, 0x5a };
	static const u8 lock[] = { 0xf0, 0xa5, 0xa5 };
	u8 elvss[ARRAY_SIZE(a31_seq_elvss_set)];
	u8 brightness[3];
	unsigned int level, gamma;
	bool hbm;
	int ret, close;

	if (!dsi || !state || !state->calibrated ||
	    state->level > A31_EA8076_MAX_BRIGHTNESS ||
	    state->temperature < -127 || state->temperature > 127)
		return -EINVAL;

	level = state->level;
	gamma = a31_brightness_table[level];
	hbm = level > A31_EA8076_UI_MAX;
	brightness[0] = 0x51;
	brightness[1] = (gamma >> 8) & 3;
	brightness[2] = gamma & 0xff;
	memcpy(elvss, a31_seq_elvss_set, sizeof(elvss));
	elvss[6] = a31_elvss_table[level];
	elvss[8] = state->otp_normal;
	elvss[9] = state->otp_hbm;
	elvss[46] = (state->temperature < 0 ? BIT(7) : 0) |
		    abs(state->temperature);

	ret = TX(dsi, unlock);
	if (ret < 0)
		return ret;
	if (state->transition_dimming)
		ret = hbm ? TX(dsi, a31_seq_hbm_on) : TX(dsi, a31_seq_hbm_off);
	else
		ret = hbm ? TX(dsi, a31_seq_hbm_on_dimming_off) :
			    TX(dsi, a31_seq_hbm_off_dimming_off);
	if (ret >= 0)
		ret = TX(dsi, elvss);
	if (ret >= 0)
		ret = TX(dsi, brightness);
	if (ret >= 0)
		ret = TX(dsi, a31_seq_acl_dim_offset);
	if (ret >= 0)
		ret = state->acl_dimming ? TX(dsi, a31_seq_acl_dim_on) :
					   TX(dsi, a31_seq_acl_dim_off);
	if (ret >= 0) {
		if (state->mask_active || !state->adaptive_control)
			ret = TX(dsi, a31_seq_acl_off);
		else
			ret = hbm ? TX(dsi, a31_seq_acl_08p) :
				    TX(dsi, a31_seq_acl_15p);
	}
	close = TX(dsi, lock);
	return ret < 0 ? ret : close;
}

MODULE_LICENSE("GPL");

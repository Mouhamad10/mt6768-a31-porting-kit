// SPDX-License-Identifier: GPL-2.0
/*
 * EA8076 OTP transport, based on Samsung stock smcdsd_panel.c and
 * mt6768/dispsys/ddp_dsi.c. Caller holds the panel transaction lock.
 * Select GPARA width only after checking the actual board configuration.
 */
#include <linux/errno.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/string.h>
#include <drm/drm_mipi_dsi.h>

int a31_ea8076_read_otp(struct mipi_dsi_device *dsi, unsigned int gpara_width,
			u8 *otp, size_t len);

static int a31_read_slice(struct mipi_dsi_device *dsi, unsigned int width,
			  u8 reg, unsigned int offset, u8 *buf, size_t len)
{
	u8 gpara[4] = { 0xb0, 0, 0, 0 };
	u8 request[2] = { reg, 0 };
	ssize_t ret;
	int retry = 2;

	do {
		if (offset) {
			if (width == 2) {
				gpara[1] = offset;
			} else if (width == 3) {
				gpara[1] = offset;
				gpara[2] = reg;
			} else {
				gpara[1] = offset >> 8;
				gpara[2] = offset & 0xff;
				gpara[3] = reg;
			}
			ret = mipi_dsi_dcs_write_buffer(dsi, gpara, width);
			if (ret < 0)
				continue;
		}
		ret = mipi_dsi_set_maximum_return_packet_size(dsi, len);
		if (ret < 0)
			continue;
		/* MT6768 stock uses generic two-parameter reads for >= B0. */
		if (reg >= 0xb0)
			ret = mipi_dsi_generic_read(dsi, request, sizeof(request),
						    buf, len);
		else
			ret = mipi_dsi_dcs_read(dsi, reg, buf, len);
		if (ret == len)
			return 0;
		if (ret >= 0)
			ret = -EIO;
	} while (--retry);

	return ret;
}

int a31_ea8076_read_otp(struct mipi_dsi_device *dsi, unsigned int gpara_width,
			u8 *otp, size_t len)
{
	static const u8 unlock[] = { 0xf0, 0x5a, 0x5a };
	static const u8 lock[] = { 0xf0, 0xa5, 0xa5 };
	u8 data[46];
	size_t offset;
	int ret, close;

	if (!dsi || !otp || len != sizeof(data) ||
	    gpara_width < 2 || gpara_width > 4)
		return -EINVAL;

	ret = mipi_dsi_dcs_write_buffer(dsi, unlock, sizeof(unlock));
	if (ret < 0)
		return ret;
	for (offset = 0; offset < sizeof(data); offset += 10) {
		ret = a31_read_slice(dsi, gpara_width, 0xb7, offset,
				     data + offset,
				     min_t(size_t, 10, sizeof(data) - offset));
		if (ret < 0)
			break;
	}
	close = mipi_dsi_dcs_write_buffer(dsi, lock, sizeof(lock));
	if (ret < 0)
		return ret;
	if (close < 0)
		return close;
	memcpy(otp, data, sizeof(data));
	return 0;
}

MODULE_LICENSE("GPL");

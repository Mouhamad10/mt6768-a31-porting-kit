// SPDX-License-Identifier: GPL-2.0
/*
 * A31 EA8076 panel lifecycle coordinator. The host must explicitly complete
 * its LP11 transition between power-on and reset/command initialization.
 * This is not a registered panel: device binding and host timing remain gates.
 */
#include <linux/errno.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <drm/drm_mipi_dsi.h>
#include "a31_ea8076_session.h"

static int a31_calibration(struct mipi_dsi_device *dsi, void *ctx)
{
	struct a31_ea8076_session *s = ctx;

	return a31_ea8076_read_otp(dsi, &s->backlight);
}

static int a31_brightness(struct mipi_dsi_device *dsi, void *ctx)
{
	struct a31_ea8076_session *s = ctx;

	return a31_ea8076_apply_backlight(dsi, &s->backlight);
}

static const struct a31_ea8076_ops a31_ops = {
	.read_calibration = a31_calibration,
	.set_brightness = a31_brightness,
};

void a31_ea8076_session_init(struct a31_ea8076_session *s,
			     struct mipi_dsi_device *dsi,
			     struct regulator *vdd18, struct regulator *vdd30,
			     struct gpio_desc *reset)
{
	mutex_init(&s->lock);
	s->dsi = dsi;
	s->power = (struct a31_ea8076_power) {
		.vdd18 = vdd18, .vdd30 = vdd30, .reset = reset,
	};
	s->backlight = (struct a31_ea8076_backlight) {
		.level = 128, .temperature = 25,
		.transition_dimming = true, .adaptive_control = true,
		.acl_dimming = true,
	};
	s->initialized = false;
	s->enabled = false;
}

int a31_ea8076_session_power_on(struct a31_ea8076_session *s)
{
	int ret;

	mutex_lock(&s->lock);
	if (!s->dsi)
		ret = -EINVAL;
	else if (s->power.vdd18_on && s->power.vdd30_on)
		ret = 0;
	else
		ret = a31_ea8076_power_enable(&s->power);
	mutex_unlock(&s->lock);
	return ret;
}

/* Only call after the DSI host has actually reached LP11. */
int a31_ea8076_session_prepare_lp11(struct a31_ea8076_session *s)
{
	int ret, cleanup;

	mutex_lock(&s->lock);
	if (s->initialized) {
		ret = 0;
		goto out;
	}
	if (!s->dsi || !s->power.vdd18_on || !s->power.vdd30_on) {
		ret = -EINVAL;
		goto out;
	}
	ret = a31_ea8076_reset_enable(&s->power);
	if (!ret)
		ret = a31_ea8076_init_commands(s->dsi, &a31_ops, s);
	if (!ret) {
		s->initialized = true;
		goto out;
	}
	/* Power off failed initialization; do not retain stale calibration. */
	s->backlight.calibrated = false;
	cleanup = a31_ea8076_power_disable(&s->power);
	if (cleanup)
		dev_err(&s->dsi->dev, "EA8076 rollback failed: %d\n", cleanup);
out:
	mutex_unlock(&s->lock);
	return ret;
}

int a31_ea8076_session_enable(struct a31_ea8076_session *s)
{
	int ret = 0;

	mutex_lock(&s->lock);
	if (!s->initialized)
		ret = -EINVAL;
	else if (!s->enabled) {
		ret = a31_ea8076_display_on(s->dsi);
		if (!ret)
			s->enabled = true;
	}
	mutex_unlock(&s->lock);
	return ret;
}

int a31_ea8076_session_unprepare(struct a31_ea8076_session *s)
{
	int ret = 0, power;

	mutex_lock(&s->lock);
	if (s->initialized)
		ret = a31_ea8076_sleep(s->dsi);
	s->initialized = false;
	s->enabled = false;
	s->backlight.calibrated = false;
	power = a31_ea8076_power_disable(&s->power);
	mutex_unlock(&s->lock);
	return ret ? ret : power;
}
/*
 * Serialize updates with suspend/resume and commit cached values only after
 * all DSI writes complete. The caller supplies the actual panel temperature.
 * A subsequent retry sends the entire payload, not a partially cached delta.
 */
int a31_ea8076_session_set_brightness(struct a31_ea8076_session *s,
				      unsigned int level, int temperature,
				      bool adaptive_control, bool mask_active)
{
	struct a31_ea8076_backlight next;
	int ret;

	if (!s || level > 365 || temperature < -127 || temperature > 127)
		return -EINVAL;

	mutex_lock(&s->lock);
	next = s->backlight;
	next.level = level;
	next.temperature = temperature;
	next.adaptive_control = adaptive_control;
	next.mask_active = mask_active;
	if (!s->initialized || !s->enabled || !next.calibrated) {
		ret = -EHOSTDOWN;
		goto out;
	}
	ret = a31_ea8076_apply_backlight(s->dsi, &next);
	if (!ret)
		s->backlight = next;
out:
	mutex_unlock(&s->lock);
	return ret;
}

MODULE_LICENSE("GPL");

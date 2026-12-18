/* SPDX-License-Identifier: GPL-2.0 */
#ifndef A31_EA8076_SESSION_H
#define A31_EA8076_SESSION_H

#include <linux/mutex.h>
#include "a31_ea8076.h"

/* Host/panel adapter owns this object and its regulator/GPIO references. */
struct a31_ea8076_session {
	struct mutex lock;
	struct mipi_dsi_device *dsi;
	struct a31_ea8076_power power;
	struct a31_ea8076_backlight backlight;
	bool initialized;
	bool enabled;
};

void a31_ea8076_session_init(struct a31_ea8076_session *s,
			     struct mipi_dsi_device *dsi,
			     struct regulator *vdd18, struct regulator *vdd30,
			     struct gpio_desc *reset);
int a31_ea8076_session_power_on(struct a31_ea8076_session *s);
/* The host must have reached LP11 before calling prepare. */
int a31_ea8076_session_prepare_lp11(struct a31_ea8076_session *s);
int a31_ea8076_session_enable(struct a31_ea8076_session *s);
int a31_ea8076_session_unprepare(struct a31_ea8076_session *s);
int a31_ea8076_session_set_brightness(struct a31_ea8076_session *s,
				      unsigned int level, int temperature,
				      bool adaptive_control, bool mask_active);
#endif

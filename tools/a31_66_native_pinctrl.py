#!/usr/bin/env python3
"""Adapt MT6768 pin data and race-free operations to the pinned native ACK.
No platform driver registration: separate A31 EINT topology is not yet ported.
"""
import argparse
import hashlib
from pathlib import Path

PINS = {
    "donor": "fa697b69a81237faec6faa4f3f19219b20bf3dac3bbe8c1217f9f6959fc9310d",
    "donor_common": "7b97556a7344a29c8ac7bfc1a3bbeccd097b9ff4fef9be4abd41acf0c326ec68",
    "native_common": "9bcc1316e4d9d944d77841e739e570c0a52ec4b92012e11261c056298f1a8fe9",
}
BASES = ("gpio", "iocfg_lt", "iocfg_lm", "iocfg_lb", "iocfg_bl", "iocfg_rm",
         "iocfg_rb", "iocfg_rt", "iocfg_tl")


def pinned(raw, role):
    if hashlib.sha256(raw).hexdigest() != PINS[role]:
        raise ValueError("unreviewed source: " + role)
    return raw.decode()


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("unexpected source anchor: " + old[:70])
    return source.replace(old, new, 1)


def generate(donor, donor_common, native_common):
    s = pinned(donor, "donor")
    d = pinned(donor_common, "donor_common")
    n = pinned(native_common, "native_common")
    for token in ("#define SET_OFFSET 0x4", "#define CLR_OFFSET 0x8",
                  "#define MWR_OFFSET 0xC"):
        if token not in d:
            raise ValueError("unexpected donor alias offsets")
    # Keep native data layouts; scope special write semantics to this SoC.
    # Both native and donor use the same field descriptor for these helpers.
    start = d.index("static void mtk_hw_set_value_race_free(")
    end = d.index("static int mtk_hw_pin_field_lookup(", start)
    helpers = d[start:end].replace("SET_OFFSET", "A31_SET_OFFSET").replace(
        "CLR_OFFSET", "A31_CLR_OFFSET").replace("MWR_OFFSET", "A31_MWR_OFFSET")
    n = once(n, '#include <linux/of_irq.h>', '#include <linux/of_irq.h>\n#include <linux/of.h>')
    n = once(n, "static int mtk_hw_pin_field_lookup(",
             "#define A31_SET_OFFSET 0x4\n#define A31_CLR_OFFSET 0x8\n#define A31_MWR_OFFSET 0xC\n\n"
             + helpers + "static int mtk_hw_pin_field_lookup(")
    n = once(n, """	if (!pf.next)
		mtk_rmw(hw, pf.index, pf.offset, pf.mask << pf.bitpos,
			(value & pf.mask) << pf.bitpos);
	else
		mtk_hw_write_cross_field(hw, &pf, value);""",
             """	if (!pf.next &&
	    of_device_is_compatible(hw->dev->of_node, "mediatek,mt6768-pinctrl")) {
		if (field == PINCTRL_PIN_REG_MODE) {
			/* Bit 3 enables the masked mode write, not a mux value. */
			if (value > 7)
				return -EINVAL;
			mtk_hw_set_mode_race_free(hw, &pf, value);
		} else {
			mtk_hw_set_value_race_free(hw, &pf, value);
		}
	} else if (!pf.next) {
		mtk_rmw(hw, pf.index, pf.offset, pf.mask << pf.bitpos,
			(value & pf.mask) << pf.bitpos);
	} else {
		mtk_hw_write_cross_field(hw, &pf, value);
	}""")
    names = ", ".join('"' + x + '"' for x in BASES)
    s = once(s, "static const struct mtk_pin_soc mt6768_data = {",
             "/* Exact names from A31 composed DTB /pinctrl. */\n"
             "static const char * const mt6768_base_names[] = { " + names + " };\n\n"
             "static const struct mtk_pin_soc mt6768_data = {")
    s = once(s, """	.capability_flags = FLAG_RACE_FREE_ACCESS
				| FLAG_DRIVE_SET_RAW,""",
             """	.base_names = mt6768_base_names,
	.nbase_names = ARRAY_SIZE(mt6768_base_names),
	.drive_set = mtk_pinconf_drive_set_raw,
	.drive_get = mtk_pinconf_drive_get_raw,""")
    # Do not claim native Paris probe supports the board's separate EINT
    # phandle/4-cell interrupt format. Retain the descriptor for compile only.
    start = s.index("static const struct of_device_id mt6768_pinctrl_of_match[]")
    end = s.index('MODULE_LICENSE("GPL v2");', start)
    s = s[:start] + """/* Fixture only: no driver registration or EINT activation. */
static const struct mtk_pin_soc * __used a31_pinctrl_fixture_data(void)
{
	return &mt6768_data;
}

""" + s[end:]
    return s, n


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("donor", type=Path)
    p.add_argument("donor_common", type=Path)
    p.add_argument("native_common", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    s, n = generate(a.donor.read_bytes(), a.donor_common.read_bytes(),
                    a.native_common.read_bytes())
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "a31-pinctrl-native.c").write_text(s)
    (a.out / "a31-pinctrl-common-native.c").write_text(n)

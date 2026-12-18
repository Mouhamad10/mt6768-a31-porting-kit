#!/usr/bin/env python3
"""Stage the stock MT6768 debounce selector saturation on pinned native EINT.

Only the exact MT6768 compatible receives this change. Delay, software
debounce, IRQ lifetime and registration remain separate, unresolved gates.
"""
import argparse
import hashlib
from pathlib import Path

PIN = "d86305d9d33a7659083483b6a86917b0110856004ff83738b511a6dc1d0ae8dd"
HELPER = """static unsigned int a31_eint_debounce_selector(unsigned int selector,
                                               unsigned int count,
                                               unsigned int mt6768)
{
	if (mt6768 && count && selector == count)
		return count - 1;
	return selector;
}
"""
ANCHOR = """	if (!mtk_eint_get_mask(eint, eint_num)) {
		mtk_eint_mask(d);"""
PATCH = """	if (of_device_is_compatible(eint->dev->of_node,
				    "mediatek,mt6768-pinctrl")) {
		if (!eint->num_db_time)
			return -EINVAL;
		dbnc = a31_eint_debounce_selector(dbnc, eint->num_db_time, 1);
	}

"""


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("unexpected native EINT anchor: " + old[:60])
    return source.replace(old, new, 1)


def generate(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unreviewed native EINT source")
    source = raw.decode()
    source = once(source, "#include <linux/of_irq.h>",
                  "#include <linux/of.h>\n#include <linux/of_irq.h>")
    source = once(source, "int mtk_eint_set_debounce(",
                  HELPER + "\nint mtk_eint_set_debounce(")
    return once(source, ANCHOR, PATCH + ANCHOR)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("test", type=Path)
    args = parser.parse_args()
    if args.native.resolve() == args.output.resolve():
        raise ValueError("refuse in-place input modification")
    source = generate(args.native.read_bytes())
    args.output.write_text(source)
    # Compile the exact helper from the generated source on the CI host.
    start = source.index("static unsigned int a31_eint_debounce_selector(")
    end = source.index("\nint mtk_eint_set_debounce(", start)
    args.test.write_text("#include <assert.h>\n" + source[start:end] + """
int main(void)
{
    const unsigned int times[] = {156,313,625,1250,20000,40000,80000,160000,320000,640000};
    const unsigned int count = sizeof(times)/sizeof(times[0]);
    const unsigned int cases[] = {0,156,157,313,314,640000,640001,~0U};
    const unsigned int expected[] = {0,0,1,1,2,9,9,9};
    unsigned int j, i;
    for (j = 0; j < sizeof(cases)/sizeof(cases[0]); ++j) {
        unsigned int selector = count;
        for (i = 0; i < count; ++i)
            if (cases[j] <= times[i]) { selector = i; break; }
        assert(a31_eint_debounce_selector(selector, count, 1) == expected[j]);
        assert(a31_eint_debounce_selector(selector, count, 0) == selector);
    }
    assert(a31_eint_debounce_selector(0, 0, 1) == 0);
    return 0;
}
""")


if __name__ == "__main__":
    main()

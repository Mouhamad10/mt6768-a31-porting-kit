#!/usr/bin/env python3
"""Generate a board-specific, pre-registration bootdevice naming candidate."""
from pathlib import Path
import argparse

HELPER = r'''
/*
 * A315F stock userspace expects /dev/block/platform/bootdevice/by-name.
 * Select the name before device_add(), not by renaming a live device.
 * Opt in on the reviewed eMMC node only; never change another board.
 */
static bool a31_stock_bootdevice_name(struct device_node *np,
				     struct platform_device *pdev,
				     struct device *parent)
{
	const struct resource *r;
	u32 width;

	if (parent || !np || !np->parent || np->parent->parent ||
	    !of_machine_is_compatible("samsung,a31") ||
	    !of_device_is_compatible(np, "mediatek,mt6768-mmc") ||
	    !of_property_read_bool(np, "samsung,a31-stock-bootdevice-name") ||
	    !of_property_read_bool(np, "non-removable") ||
	    of_property_read_u32(np, "bus-width", &width) || width != 8 ||
	    !pdev->num_resources)
		return false;

	r = &pdev->resource[0];
	return resource_type(r) == IORESOURCE_MEM &&
	       r->start == 0x11230000 && resource_size(r) == 0x10000;
}

'''
OLD = '''	if (bus_id)
		dev_set_name(&dev->dev, "%s", bus_id);
	else
		of_device_make_bus_id(&dev->dev);
'''
NEW = '''	if (bus_id)
		dev_set_name(&dev->dev, "%s", bus_id);
	else if (a31_stock_bootdevice_name(np, dev, parent)) {
		rc = dev_set_name(&dev->dev, "bootdevice");
		if (rc) {
			platform_device_put(dev);
			return NULL;
		}
	} else
		of_device_make_bus_id(&dev->dev);
'''
def transform(src):
    anchor = "/**\n * of_device_alloc - Allocate and initialize an of_device"
    if src.count(anchor) != 1 or "a31_stock_bootdevice_name" in src:
        raise ValueError("Unexpected OF platform source")
    start = src.index("struct platform_device *of_device_alloc(")
    end = src.index("EXPORT_SYMBOL(of_device_alloc);", start)
    part = src[start:end]
    if part.count(OLD) != 1:
        raise ValueError("Unexpected of_device_alloc naming block")
    return (src[:start] + part.replace(OLD, NEW, 1) + src[end:]).replace(
        anchor, HELPER + anchor, 1)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    a = p.parse_args()
    a.source.write_text(transform(a.source.read_text()))

#!/usr/bin/env python3
"""Deterministically adapt the pinned A31 S2MU106 fuel-gauge source for Linux 6.6."""

from pathlib import Path
import sys

source_path = Path(sys.argv[1])
compat_path = Path(sys.argv[2])
source = source_path.read_text()

def replace_once(old, new):
    global source
    if source.count(old) != 1:
        raise SystemExit(f"Unexpected fuel-gauge source layout: {old!r}")
    source = source.replace(old, new, 1)

replace_once(
    "static int s2mu106_fuelgauge_probe(struct i2c_client *client,\n"
    "\t\t\t\tconst struct i2c_device_id *id)\n",
    "static int s2mu106_fuelgauge_probe(struct i2c_client *client)\n",
)
replace_once(
    "static int s2mu106_fg_get_property(struct power_supply *psy,\n"
    "\t\tenum power_supply_property psp,\n"
    "\t\tunion power_supply_propval *val)\n"
    "{\n",
    "static int s2mu106_fg_get_property(struct power_supply *psy,\n"
    "\t\tenum power_supply_property psp,\n"
    "\t\tunion power_supply_propval *val)\n"
    "{\n",
)
get_property = source.index("static int s2mu106_fg_get_property(")
get_property_switch = source.index("\tswitch (psp) {\n", get_property)
source = (source[:get_property_switch]
          + "\tswitch ((int)psp) {\n"
          + source[get_property_switch + len("\tswitch (psp) {\n"):])
replace_once(
    "#if defined(CONFIG_BATTERY_AGE_FORECAST)\n\tint len, i;\n#endif\n",
    "\tint len;\n#if defined(CONFIG_BATTERY_AGE_FORECAST)\n\tint i;\n#endif\n",
)
replace_once(
    '\t\tbattery_wakeup_source_init(&client->dev, &fuelgauge->fuel_alert_ws, "fuel_alerted");\n',
    '\t\tfuelgauge->fuel_alert_ws = wakeup_source_register(&client->dev, "fuel_alerted");\n'
    + "\t\tif (!fuelgauge->fuel_alert_ws) {\n"
    + "\t\t\tret = -ENOMEM;\n"
    + "\t\t\tgoto err_supply_unreg;\n"
    + "\t\t}\n",
)
alert_start = source.index("\tfuelgauge->is_fuel_alerted = false;\n")
alert_end = source.index("\nerr_supply_unreg:\n", alert_start)
alert_body = source[alert_start:alert_end]
if alert_body.count("goto err_supply_unreg;") != 3:
    raise SystemExit("Unexpected fuel-gauge alert error paths")
# The first branch is wakeup-source allocation failure; the two later
# branches must release the successfully registered wakeup source.
first = alert_body.index("goto err_supply_unreg;")
alert_body = (alert_body[:first + len("goto err_supply_unreg;")]
              + alert_body[first + len("goto err_supply_unreg;"):].replace(
                  "goto err_supply_unreg;",
                  "goto err_wakeup_source_unregister;",
              ))
source = source[:alert_start] + alert_body + source[alert_end:]
replace_once(
    "\tfuelgauge->psy_fg = power_supply_register(\n",
    "\tfuelgauge->psy_fg = devm_power_supply_register(\n",
)
replace_once(
    "\tif (!fuelgauge->psy_fg) {\n"
    '\t\tpr_err("%s: Failed to Register psy_fg\\n", __func__);\n'
    "\t\tret = PTR_ERR(fuelgauge->psy_fg);\n"
    "\t\tgoto err_data_free;\n"
    "\t}\n",
    "\tif (IS_ERR(fuelgauge->psy_fg)) {\n"
    '\t\tpr_err("%s: Failed to Register psy_fg\\n", __func__);\n'
    "\t\tret = PTR_ERR(fuelgauge->psy_fg);\n"
    "\t\tgoto err_data_free;\n"
    "\t}\n",
)
replace_once(
    "err_supply_unreg:\n"
    "\tpower_supply_unregister(fuelgauge->psy_fg);\n"
    "err_data_free:\n"
    "\tif (client->dev.of_node)\n"
    "\t\tkfree(fuelgauge->pdata);\n\n"
    "err_parse_dt:\n",
    "err_wakeup_source_unregister:\n"
    "\twakeup_source_unregister(fuelgauge->fuel_alert_ws);\n"
    "err_supply_unreg:\n"
    "err_data_free:\n"
    "err_parse_dt:\n",
)
start = source.index("static int s2mu106_fuelgauge_remove(")
end = source.index("\n}\n", start) + 3
removal = source[start:end]
if "wakeup_source_unregister(fuelgauge->fuel_alert_ws);" not in removal:
    raise SystemExit("Unexpected fuel-gauge remove callback layout")
removal = """static void s2mu106_fuelgauge_remove(struct i2c_client *client)
{
\tstruct s2mu106_fuelgauge_data *fuelgauge = i2c_get_clientdata(client);

\tif (!fuelgauge)
\t\treturn;

\tif (fuelgauge->pdata && fuelgauge->pdata->fuel_alert_soc >= 0) {
\t\tif (fuelgauge->pdata->fg_irq > 0) {
\t\t\tif (fuelgauge->fg_irq > 0) {
\t\t\t\tdisable_irq_wake(fuelgauge->fg_irq);
\t\t\t\tfree_irq(fuelgauge->fg_irq, fuelgauge);
\t\t\t}
\t\t\tcancel_delayed_work_sync(&fuelgauge->isr_work);
\t\t}
\t\tif (fuelgauge->fuel_alert_ws)
\t\t\twakeup_source_unregister(fuelgauge->fuel_alert_ws);
\t}
\tif (fuelgauge->psy_chg)
\t\tpower_supply_put(fuelgauge->psy_chg);
\tif (fuelgauge->psy_bat)
\t\tpower_supply_put(fuelgauge->psy_bat);
\ti2c_set_clientdata(client, NULL);
\tmutex_destroy(&fuelgauge->fg_lock);
\tkfree(fuelgauge);
}
"""
source = source[:start] + removal + source[end:]
replace_once(
    'static const struct of_device_id s2mu106_fuelgauge_match_table[] = {\n'
    '\t{ .compatible = "samsung,s2mu106-fuelgauge",},\n'
    '\t{},\n'
    '};\n'
    '#else\n',
    'static const struct of_device_id s2mu106_fuelgauge_match_table[] = {\n'
    '\t{ .compatible = "samsung,s2mu106-fuelgauge",},\n'
    '\t{},\n'
    '};\n'
    'MODULE_DEVICE_TABLE(of, s2mu106_fuelgauge_match_table);\n'
    '#else\n',
)
replace_once(
    'static const struct i2c_device_id s2mu106_fuelgauge_id[] = {\n'
    '\t{"s2mu106-fuelgauge", 0},\n'
    '\t{}\n'
    '};\n',
    'static const struct i2c_device_id s2mu106_fuelgauge_id[] = {\n'
    '\t{"s2mu106-fuelgauge", 0},\n'
    '\t{}\n'
    '};\n'
    'MODULE_DEVICE_TABLE(i2c, s2mu106_fuelgauge_id);\n',
)
source_path.write_text(source)

compat_path.write_text("""/* A31 Samsung power-supply ABI retained for the staged 6.6 port. */
#include <linux/power_supply.h>
#define POWER_SUPPLY_HEALTH_MAX (POWER_SUPPLY_HEALTH_NO_BATTERY + 1)
enum a31_samsung_power_supply_property {
\tPOWER_SUPPLY_PROP_CHARGING_ENABLED = POWER_SUPPLY_PROP_SERIAL_NUMBER + 1,
\tPOWER_SUPPLY_PROP_CURRENT_FULL,
\tPOWER_SUPPLY_PROP_SOH,
\tPOWER_SUPPLY_PROP_MAX,
};
#define POWER_SUPPLY_EXT_PROP_MAX (POWER_SUPPLY_PROP_MAX + 256)
#define POWER_SUPPLY_LSI_PROP_VCHGIN 10021
#define POWER_SUPPLY_LSI_PROP_VWCIN 10022
#define POWER_SUPPLY_LSI_PROP_VSYS 10024
#define POWER_SUPPLY_LSI_PROP_ICHGIN 10029
#define POWER_SUPPLY_LSI_PROP_IWCIN 10030
""")

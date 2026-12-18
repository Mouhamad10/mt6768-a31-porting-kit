# Guide 0027 — A315F first-stage storage naming

17 December 2026 · [Previous](Guide_0026.md) · [1d212b091456580eaa17d50a1c69a2fb3d561f18](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/1d212b091456580eaa17d50a1c69a2fb3d561f18) · [Preflight #144](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49999941037)

One implementation authored and pushed this interval, one accepted, no pending or failed changes. Strict implementation count 14/20.

Both [reference ramdisks](../../sources/a31-6.6-first-stage-ramdisk-evidence.json) require bootdevice and contain zero modules. The cumulative kernel now includes the existing scoped OF naming helper. Only the new mt6768-a315f-first-stage.dtb opts in. Local tests rejected missing opt-in, modular MMC block and an extra removable-host change.

Downloaded [bundle 17092705753](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49999941037/artifacts/17092705753) and verified sha256:39ab98a692d4c1b8e24d4f89c762b044b8b9401edb45a2776d54ee0b3b20dbc1 and every internal checksum. Rechecked both A315F DTBs, built-in dependencies and the property string in Image. This does not prove the OF call path, Android by-name links or first-stage mounts.

Next verify parent and bus_id at platform registration and validate the matching ramdisk and fstab through a private boot-v2 round trip. No AVB policy edits, physical boot or flash.

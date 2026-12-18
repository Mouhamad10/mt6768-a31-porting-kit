# Guide 0024 — A315F MSDC interrupt routing

17 December 2026 · [Previous](Guide_0023.md) · [415849033efe1694145928264b2e016bef26480b](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/415849033efe1694145928264b2e016bef26480b) · [Preflight #141](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49988426261)

One authored and pushed implementation this interval, one accepted, zero pending or failed. Strict total 11/20.

The #140 hosts inherited four-cell GIC level-high interrupts. Apply the stock and working [evidence](../../sources/a31-6.6-current-msdc-irq-evidence.json) locally via sysirq with three-cell level-low specifiers 0 100 8 and 0 101 8. Keep the root GIC parent. Local mutations rejected bad interrupt data, wrong parent and competing interrupts-extended. Cumulative CI checked both DTBs and four linked SYSIRQ functions.

Downloaded [bundle 17087596726](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49988426261/artifacts/17087596726), verified sha256:3b8e381a63f5b77896b4e575f574a93c243c768c3480f885ef2c1205860a06fc and all SHA256SUMS entries. Reparsed storage and boot DTBs, verified both routes and checked System.map. Compared with #140, the only new or modified boot DT properties were interrupts and interrupt-parent on the two hosts.

Next compare the supply phandles and pin states with stock evidence and linked provider mappings. Electrical operation and physical boot remain untested.

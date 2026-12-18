# Guide 0025 — A315F SD supply

17 December 2026 · [Previous](Guide_0024.md) · [e39707319566af9c53df09fd1b4886898315bdad](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/e39707319566af9c53df09fd1b4886898315bdad) · [Preflight #142](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49992155694)

One implementation authored and pushed this interval, one accepted, zero pending or failed. Strict implementation count 12/20, independent of boot readiness.

[Working DT evidence](../../reports/a31-6.6-board-storage-v2-local.json) selects ldo_vmch. Local regression rejected the old VMCH_EINT_LOW selection and a crossed pin state, accepted corrected mapping. CI verifies VEMC, VMCH and VMC targets, unchanged regulator properties and six pin state references in both trees.

Downloaded [bundle 17087719937](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49992155694/artifacts/17087719937), verified sha256:9552efcc0118a6fd742fc8b66ab41940c207dde9c0a7a557de5497be50f7e6cf and all SHA256SUMS entries. Rechecked both DTBs. Only SD vmmc-supply changed in the parsed boot DT compared with #141.

Next reconcile GPIO9 in legacy board source with GPIO18 in working DT and the actual /pinctrl/mmc1default/pins_insert state. Preserve variant boundaries. No electrical, SD insertion or boot test.

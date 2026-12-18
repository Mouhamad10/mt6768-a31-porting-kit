# Guide 0026 — A315F SD detection

17 December 2026 · [Previous](Guide_0025.md) · [43e75b1f53c3be1048021c9c4fb4aaaa866852ea](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/43e75b1f53c3be1048021c9c4fb4aaaa866852ea) · [Preflight #143](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49996019846)

One authored and pushed implementation this interval, one accepted, zero pending or failed. Strict implementation count 13/20, independent of boot readiness.

[Working evidence](../../reports/a31-6.6-board-storage-v2-local.json) and mmc1default/pins_insert agree on GPIO18 while legacy source indicates GPIO9. Keep the shared DT intact. Local negative tests rejected unchanged GPIO9, wrong controller and unrelated root changes. CI checked the default pin state and exact property delta.

Downloaded [bundle 17089624464](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49996019846/artifacts/17089624464), verified sha256:577fe3531de082e80c09d7eded5e838c8d4561f4a5389dcff60e36ea6e54d59d and all SHA256SUMS entries. Reparsed both boot trees. Only /mmc@11240000/cd-gpios differs from the shared tree, retaining controller 0x31 and active high. No assumption about A315G.

Next verify first-stage storage and ramdisk selection against the A315F-specific tree. No physical card detection or boot test.

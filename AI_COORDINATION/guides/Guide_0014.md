# Guide 0014 — Disabled SMI fallback collisions removed and cumulatively accepted

Previous: Guide_0013. Scope: A31 Linux 6.6 only. No physical-device result is claimed.

## Strict milestone accounting

- Strictly accepted implementation milestones are now **7/20**.
- The accepted implementation is [`f834e320`](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/f834e320f7c27c1fc302d3dea3fb4e3d4fcb0778).
- Later commits `afa5252c` and `fe6a0cd1` are preserved as newer CI/integration work, but are not counted here as additional accepted device implementation milestones.
- Failed historical attempts remain failed; this guide records only the corrected integrated evidence.

## Root cause and targeted correction

The pinned donor header `include/soc/mediatek/smi.h` defined `mtk_smi_golden_set` and `smi_ut_dump_get` as non-static fallback functions when `CONFIG_DEVICE_MODULES_MTK_SMI=n`. Every translation unit therefore emitted the same strong global definitions. The repository transformer pins the exact donor-header SHA256 and changes only those disabled-feature fallbacks to `static inline`; enabled-SMI declarations and real providers are not replaced.

Three focused tests prove exact conversion, donor-drift rejection and double-application rejection. Compiler and linker diagnostics remain enabled.

## Verified CI and artifacts

- [System heap run 49818193504](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49818193504) succeeded. Artifact `17007758916`, ZIP SHA256 `692b1e4ab4b68430a29a3f54c3007c3ee79df664b15f1c1740e421dde110a232`.
- [Final native providers run 49818193544](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49818193544) succeeded. Artifact `17008228473`, ZIP SHA256 `d28775fd8c5e1512788a5c1cc131e3cd0cab5c94ff37ecc3a9ce9a0199151367`.
- [Cumulative preflight #136 / 49818193629](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49818193629) succeeded through all 40 workflow steps, including all unit tests, source locks, DT composition, full GKI Image, Samsung module gates, MT6768 clock link and integration-bundle round trip.
- Integration artifact `17013265868`, ZIP SHA256 `761fe9a674764501666530e5572a6aab8ed67a839b1caee29e6599c4ecae6b43`; source inventory `17011858005`, ZIP SHA256 `24707e5f37c36412e2b7e520697427081bf79e82404dc0a0524fb8bf228f2a22`.
- External downloads of both focused artifacts matched the GitHub digests and passed every internal `SHA256SUMS` entry.
- `nm -g --defined-only` over every emitted heap/provider object found no strong definition of either corrected SMI fallback symbol.

## Remaining boundary

This removes the two accidental SMI collisions but does not solve independent module entry points. `init_module` and `cleanup_module` must be resolved by a coherent native Kbuild/module topology, not by hiding symbols or permitting multiple definitions. Run 49840396061 is useful newer dependency evidence but intentionally does not supersede the zero-missing-import final-provider closure because its object set omits those last six providers.

All listed outputs remain **NOT FLASHABLE**. No full display Image link, device boot, panel operation or hardware result is claimed.

Next: combine the verified final-provider set with the corrected SMI artifacts in one closure gate, then construct the native Kbuild topology that preserves separate module ownership without arbitrary relocatable concatenation.

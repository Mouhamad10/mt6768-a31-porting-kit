# Guide 0021 — cumulative CMDQ providers

17 December 2026 · [Previous](Guide_0020.md) · [Implementation](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/1f50f72cab4824fac047720d8bca9481a5f1c9fb) · [Preflight #137](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49968554572/job/154020895499)

One implementation authored and pushed this interval (1f50f72cab4824fac047720d8bca9481a5f1c9fb), one accepted, none pending or failed this interval. Strict total 8/20 from 7/20. The focused 31ad1bbf probe receives no separate credit.

The pinned donor worktree isolates provider edits. The cumulative build configures the providers before olddefconfig and uses the same Image build for Samsung and CMDQ. The regression check requires the exact six-module graph and verifies versioned imports. Local replay on artifact 17075540610 accepted the original and rejected missing versions, dependencies and vermagic separately.

Downloaded and checked GitHub ZIP digests and every SHA256SUMS entry for [integration bundle](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49968554572/artifacts/17079376429) and [CMDQ evidence](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49968554572/artifacts/17078319060). Direct comparisons matched .config, Module.symvers and kernel.release. Image SHA256 matched the provider record 6e2bd247d456b7eb861ea5fa5d82ee84006038fc9dae4b19e11bdb3b7979f52c. Six AArch64 ELF modules, 376 versioned imports. SMI precedes SMI debug. CMDQ requires SMI debug, IRQ debug, iommu_debug and mmprofile.

Next stage these providers alongside the five Samsung modules and verify combined depmod resolution and offline load order before considering ramdisk inclusion. They remain separate artifacts. No physical boot, runtime load or display validation. NOT FLASHABLE.

# Guide 0017 — CMDQ ownership

Previous [Guide 0016](Guide_0016.md). Strict acceptance remains 7/20. This interval adds one CI integration commit and zero accepted implementation commits. No new cumulative acceptance.

- [7dd5f74c](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/7dd5f74c0e6fdafdbf22f1e9eb5a7b829515c25d) [49889831852](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49889831852). Artifact 17041103668 confirms four direct CMDQ providers and the SMI dependency of SMI debug. Module and cumulative validation pending. ZIP SHA256 9716251376e3c608fde4a49ec7dee9400bbe2357d3da3a326acfaec8eded6098 and all internal hashes verified. Native Kbuild symbol sets match the independent link. The graph describes object dependencies only. Check actual Kconfig and module ownership of irq-dbg and iommu_debug before modpost.

Preflight [136](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49818193629) predates this batch. Independently checked ZIP 17013265868, all 23 checksum entries and ARM64 Image magic. Next validate modpost with matching config before cumulative acceptance. Keep separate module entry points. No device test or flashable image.

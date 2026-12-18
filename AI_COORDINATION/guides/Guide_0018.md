# Guide 0018 — Native CMDQ provider ownership

Previous [Guide 0017](Guide_0017.md). Strict acceptance remains 7/20. One CI audit added, zero new device implementation commits accepted. The CMDQ batch remains pending.

[Commit b38e4ee7](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/b38e4ee70a98945c3704f6906cf75a1e9418b77b) passed [run 49893382827](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49893382827). Externally verified [artifact 17043593007](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49893382827/artifacts/17043593007) against sha256:333b46f3458da65e28a816cad5499c4331279f99e6d065870182fd18b72716b2 and all internal checksums.

The donor Makefiles and Kconfig declare tristate MTK_CMDQ_MBOX_EXT, MTK_IRQ_DBG and MTK_IOMMU_MISC_DBG. The last depends on MTK_IOMMU_MISC. Only CMDQ referenced __this_module in these objects. That observation alone cannot establish module status.

Resolve the parent Kconfig dependencies and rebuild against one matching kernel configuration before MODPOST and cumulative preflight. No physical test or flashable output.

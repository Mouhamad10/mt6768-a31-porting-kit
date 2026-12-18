# Guide 0004 — MediaTek platform configuration gap
Previous: Guide_0003.md

## Evidence
- #113 (49120464142) passed immutable S2MU106 donor fetch and DT/early-log gates, then entered the full Image build.
- Downloaded and inspected #108 source inventory artifact 16669220049 (17,645,069 bytes). Its actual a31-gki-integration.config contains CONFIG_MMC_MTK=y and CONFIG_ARM_GIC_V3=y but explicitly has CONFIG_ARCH_MEDIATEK and CONFIG_MFD_MT6397 unset.
- Parsed actual mt6768-a31-storage-composed.dtb. eMMC compatible is mediatek,mt6768-mmc; required providers include mediatek,topckgen, mediatek,infracfg_ao, mediatek,mt6768-pinctrl, mediatek,mt6768-pwrap, mediatek,mt6358, and mediatek,mt6358-regulator. Resolved DT references alone do not establish that corresponding drivers are present or initialized.

## Change
- 6d245d29ca19cb43ce162237cbbdcf1708e7d929: add CONFIG_ARCH_MEDIATEK=y to the storage integration fragment. Existing final-config audit must reject an unmet requirement after olddefconfig. Preserve all prior requirements and pinned sources. This is a build-profile change, not a claim of formal GKI certification or physical boot.

## Next
Check CI for this commit and outstanding #110–113. Read exact source bindings and Kbuild/Kconfig in both pinned ACK and MT6768 module trees; verify that every listed boot provider has matching compiled driver support and necessary dependencies. Do not assume generic MFD_MT6397 solves a downstream binding or change charging settings. Distinguish static validation, driver compilation, and physical probe. Keep A31 only. No boot image published or flashed.

# Guide 0007 — First implementation batch after Guide 6
Baseline b9f20421325b06c85794094fd8d3fc8a71fa4882. User wants 20 meaningful commits and first batch of five verified. Six implementation commits authored including a corrective commit. Do not count docs or unsuccessful builds as verified.

## Verified baseline
- #114 and #115 complete success. #114 inventory 16679768576 SHA256 17c83d7f7e2fa3a6078d3889e76f5f9fccf05787307ac03f62f02b4128ac38e6 independently matched. Actual config has ARCH_MEDIATEK, MMC_MTK, COMMON_CLK_MEDIATEK, PINCTRL_MTK and MTK_INFRACFG enabled; MTK_PMIC_WRAP and MFD_MT6397 unset.
- #115 inventory 16680856481 SHA256 81918ee5ae0f0730e53ec8953f1d3c26e4f0f41d596e2555b88372ef7d657cd9 matched. Actual provider report identifies downstream clk-mt6768.c (CONFIG_COMMON_CLK_MT6768), pinctrl-mt6768.c (CONFIG_PINCTRL_MT6768), mtk-mmc.c (CONFIG_DEVICE_MODULES_MMC_MTK_PRO) and mtk-pmic-wrap.c (CONFIG_DEVICE_MODULES_MTK_PMIC_WRAP). Literal matching is not runtime or link evidence.

## Implementation batch
1. 2a02fce4274ec88d4360d0e6491906569fe687a3 — strict config parser/reporting, #116 (49124748113) building.
2. ca355c49ab21aad928df0740de4cabc79bd90d7f — enforce framework options already verified in #114, #117 (49124944109) building.
3. 180e0be5b3a3d893bcbed3da0a9d8a4686af4002 — stricter provider reference validation, #118 (49124980851) failed in storage audit.
4. 00daaed3376e8684188201e74617f152d0738954 — FDT header reservation audit and tests, #119 (49125038748) failed at same earlier gate.
5. 471f77f935cf086e26aae4e6008643db4002d7c2 — first MT6768 clock object compile probe after existing integration bundle upload; #120 (49125150871) failed at same earlier gate, probe not reached.
6. cd8e47a5751c9c02ea952260a05df2fc396224e9 — exact binary FDT path reader plus regression fixture, #121 (49125282058) pending.

## Root cause evidence
#118 log reported duplicate 0x2d between /gpio@10005000 and /gpio. Direct binary parsing of #114 and #115 storage-composed DTB (same SHA256 e8e788fd1e3f1cfc1713db6de9e354d262db3ae5bb0a6c7b434dcb12ca21cb4e, also matches #118 log) showed distinct real phandles 0x2d and 0x157 respectively. This is fdtget unit-address lookup ambiguity, not an actual duplicate. Keep strict duplicate detection. No DT node or phandle altered. Exact-reader fixture added. #121 not verified yet.

## Resume
Check #116/#117/#121; prioritize passing exact-reader regression and actual composed DT audit, then FDT header gate and clock compile probe. Diagnose actual compiler errors without suppressing checks. Do not launch redundant reruns of known-bad immutable commits; validate cumulative corrected HEAD and record which changes were revalidated. No bootable release, physical probe, or new boot image. Keep A31 only. Count implementation and verified outcomes separately.

# Guide 0015 — CMDQ ownership

Previous [Guide 0014](Guide_0014.md). Strict acceptance remains 7/20. This interval adds one implementation candidate and two audit commits. No new cumulative acceptance.

- [de604f02](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/de604f02e5105292b7df8255a0a29f5026ebe083) [49887872367](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49887872367) passed closure. Its marker test missed pre-modpost exports. Discard that column.
- [e9ad5046](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/e9ad504692db88956a8238888d34f6c28eed6f3b) [49887969421](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49887969421) corrected the test. Artifact 17041428598 passed ZIP and internal hashes. 20 objects, 869 unique imports, zero missing, only module entry duplicates. Six final exports confirmed. Three private references connect cmdq-util and mailbox. The donor groups both with helper-ext.
- [c98afd19](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/c98afd19d34e5f64f906e7cf275f3ecfd79c16ae) [49888521206](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49888521206). Relocatable ARM64 CMDQ link passed with all three private references resolved. Artifact 17040329674 passed ZIP and internal hashes. Native module build remains pending.

Preflight [136](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49818193629) predates this batch. Independently checked ZIP 17013265868, all 23 checksum entries and ARM64 Image magic. Next validate native Kbuild and modpost with matching config before cumulative acceptance. Keep separate module entry points. No device test or flashable image.

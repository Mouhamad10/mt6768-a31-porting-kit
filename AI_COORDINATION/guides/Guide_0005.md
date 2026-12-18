# Guide 0005 — Verified recovery and boot provider source audit
Previous: Guide_0004.md

## Verified
- #110 (49119681876) and #111 (49119706599) both completed successfully.
- Downloaded #111 inventory artifact 16678648689. Archive SHA256 verified: 12d5b88ba5115120f4d4ad764a6e9d6596faa35d935a42bbb40a2eb60bb3dc77.
- Verified four locked source revisions, seven resolved eMMC DT references, actual config still lacking ARCH_MEDIATEK/MFD_MT6397, and the separate MT6768 clock/pinctrl source paths.
- Inspected FDT headers of both composed DTBs in this artifact; no header memory reservation entries were present. This does not establish runtime memory safety. Boot-composed DTB SHA256: 9acd704015fd8413975798b6c5a1983d82de41f9cd10d53c068a1812083fd201.
- #112–114 were still building at inspection.

## Changes
- 468f15c934f93dc78079fe0634876f41eaa20842: record #109–111 in existing CI progress log.
- 17ba2422a43c685bab275da6da0ab3d67a295e4c: add provider source inventory. Reads resolved DT dependencies, checks literal compatible strings in C source across both locked source trees, records matching source files and direct Kbuild/Makefile object rules. Missing literal match is evidence for review, not a proof of absent driver.
- 05fd052773e1700d129cba2ebfabb20093b7d76d: wire report into existing preflight after early-log composition.
- New source audit has not yet completed CI; it is not a driver compile gate and no device drivers were enabled in this round.

## Next
Read latest CI and reports/a31-boot-provider-sources.json. Identify exact clock/pinctrl/MMC/PMIC compatible owners, Kconfig and Kbuild requirements. Prefer small isolated compile probes of necessary drivers with actual provider binding evidence. Preserve pinned inputs and earlier gates. Check #114 final config and artifacts. Do not equate source matches with compilation, registration or physical probe. No flashable boot release or device flashing. A31 only.

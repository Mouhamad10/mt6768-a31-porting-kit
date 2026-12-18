# Guide 0008 — First batch cumulative CI passes; archive completeness defect
Previous Guide_0007. User requires successful, tested, integrated changes before counting completion.

## Verified
#116 (49124748113), #117 (49124944109), and corrected cumulative #121 (49125282058) completed successfully. Historical #118–120 remain failures, not individual successes.
Downloaded #121 inventory 16681457019 and integration archive 16680664822; independently matched archive SHA256 5e43dd56eb43df93afdb1ea07e3b52fbc5d3123b69148c305455890948eefd18 and 4692f3ebefd7720ce878a5ae787d758140c534d5297eb4e203a3ff884b96a4bb.
Inventory checks:
- Image 38,423,040 bytes, SHA256 9fe009a4f707733063e81afd51d08e205ffdbcfc8839b5272211408f5563d26b, ARM64 magic valid.
- All five storage requirements pass; MediaTek framework options enabled. MTK_PMIC_WRAP and MFD_MT6397 still disabled.
- Seven eMMC DT provider references resolve exactly; seven fixed memory regions, zero header reservations, zero overlaps and missing targets; six dynamic/no-reg nodes unverified.
- First MT6768 clock object compilation passed. ELF64 AArch64 relocatable. All 20 undefined symbol names listed in probe are present in the actual Image Module.symvers. This is not modpost, a linked module, built-in driver or physical probe.
- Integration bundle reports release 6.6.144-4k-g6b8fa3c7e38b, five Samsung modules with matching vermagic. Of 21 manifest entries, 20 present and SHA/size matched; .config absent from downloaded archive despite manifest entry. Inventory config independently matched missing entry SHA256 9e144d12b69d676dd1125a9db0db73afe4e4cdc376caa7cc997f9838c74769a6. GitHub upload-artifact default hidden-file exclusion is the packaging defect. Do not claim a complete bundle or strict batch acceptance yet.

## Correction
319c93cd92f9de5ec0390094c452deb452a1478d enables hidden files for the explicitly assembled integration bundle and adds same-run download plus checks of SHA256SUMS, complete manifest file set, sizes, hashes and .config. New #122 (49127662271) queued at inspection. No credentials or source trees added to upload.
Seven implementation commits since baseline, first five changes passed cumulative CI (corrective exact-reader included), but strict artifact acceptance remains pending. Count 0/5 fully accepted until corrected round-trip succeeds; no claim of 100% project completion.

## Resume
Inspect #122 first; verify downloaded archive includes .config and all manifest entries. Then accept the first five functional changes only within their tested scope. Next attempt proper MT6768 clock module link/modpost and verify expected aliases and dependencies, without claiming runtime probe. No further batches until this round-trip gate passes. A31 only; no boot publication or flashing.

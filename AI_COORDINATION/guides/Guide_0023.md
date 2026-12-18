# Guide 0023 — native storage in cumulative Image

17 December 2026 · [Previous](Guide_0022.md). Two authored and pushed changes this interval, one historical failure, one corrected cumulative pass, zero pending. Count the corrected integration once, bringing strict acceptance to 10/20.

- [570f53fa](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/570f53fa524828acdbf25d706f69c0f172f78af8) integrated pinned native storage drivers. [#139](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49980441063) failed when the old external clock probe duplicated pll_if_on and aud_intbus_mux_sel in vmlinux.
- [84b92c19](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/84b92c19a6b768374c5c3fec90cca8c1ebfd368b) replaced that conflicting probe with exact single-owner checks, ARM64 ELF and compatible checks. [#140](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49984079472) passed including the combined module order regression. No MODPOST suppression.

Downloaded [bundle 17084518801](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49984079472/artifacts/17084518801), verified sha256:71ad89e223070a2e7d15c385ddcadf85850018be6394bd013774b832be9a159e and all SHA256SUMS. Both exports appear once in Module.symvers under vmlinux. Confirmed built-in native MMC, PINCTRL, EINT, clocks and PWRAP in .config, gpio_dump_regs_range, msdc_dump_info and mmc_dbg_register in System.map, empty missing clock list and 11 modules.load entries. The previous probe .ko is obsolete.

Next check the composed DTB against the linked controller bindings, clock parents, pin states and regulator supplies before first-stage ramdisk integration. No evidence yet of physical eMMC access, driver probing or boot.

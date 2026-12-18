# Guide 0010 — Clock linkage correction, pending validation
Previous Guide_0009. Scope: A31 only. Accepted milestones remain 5/20.

- #123 (49129803207), job 151129980971: object compiled, modpost failed with missing MODULE_LICENSE() in clk-mt6768.o. Do not count as success.
- 67247b52ea3f518fcf88e0f27ebe366209c602f8 preserves the paired S2MU106 MFD/IRQ module instead of overwriting it with the standalone object. #124 (49131208586) pending.
- 9bb9b6bd44db9298c1754a3e01d33ae99bbc92b3 launched independent source diagnostic run 49132776237, success, artifact 16683878147. Downloaded and verified ZIP SHA256 a0f2f243ba310b33a4e3944c67fca95177288061dd1955fc203c6007532b9f5e and all four source hashes. Original pinned driver declares GPL and Kconfig is tristate. Its match table has 18 compatible strings but no MODULE_DEVICE_TABLE.
- 5396fd46f3b7c38da45876732587b13b8f8b47ec stages fresh external Kbuild module probe, preserving original GPL metadata and adding OF table metadata. #125 (49132939682) still building Image. Exact patch anchors independently checked against downloaded original: one insertion, no other source change. Root cause of missing license is still a hypothesis until new Kbuild succeeds.

## Additional verified source/DT check
Local binary parser inspected all 788 nodes in #122 mt6768-a31-boot-composed.dtb, extracted from actual integration ZIP. All 18 original driver match strings resolve to exactly one node each, each locally status okay (or default). This is a static binding check, not a runtime probe. Important new blocker: original clk_mt6768_exit only prints a debug message and does not unregister its platform driver. Registration/unbind/unload lifecycle has not been audited. Keep resulting module strictly in probes/, never load/unload on hardware or include in boot module list until lifecycle and hardware ownership are verified. Prefer appropriate built-in integration if evidence supports it.

## Resume
Check #124/#125 actual jobs. If failure inspect exact log, fix narrowly. If success verify archive and module metadata, count linkage only within compile/link scope. Pinctrl follows; PMIC wrapper, regulator and MMC remain outstanding. No boot.img release or physical boot claims.

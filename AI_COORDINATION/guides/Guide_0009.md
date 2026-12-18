# Guide 0009 — First batch accepted, second batch starts
Previous: Guide_0008.md. Scope remains A31 Linux 6.6; no A41 or GSI changes.

## Acceptance
#122 (49127662271) completed successfully including the same-run archive download and verification and MT6768 clock object probe. Downloaded both artifacts independently:
- inventory 16682661492 SHA256 7f20844538122a81099765cac617964b35f9b479f512fe6f71135169c35aaf2b
- integration 16682377585 SHA256 55c1e7ac02314853ad22c50629655f1095760d09d72b576fcdde3c72dc9745ed
Both archive digests matched. All 21 manifest entries matched actual size and SHA256; .config present; no unexpected files. Release 6.6.144-4k-g6b8fa3c7e38b, commit 319c93cd92f9de5ec0390094c452deb452a1478d.
Final configuration confirms five platform/storage requirements. Exact DT provider and static fixed/header reservation checks passed. Six dynamic/no-reg memory regions remain outside runtime validation. Clock object report contains 21 undefined symbols (correction to earlier count of 20), all exported by vmlinux in actual Module.symvers. Linkage not yet proven at this checkpoint.

First five functional changes after Guide 6 now accepted in their actual tested scope: strict config requirements, platform framework settings, exact FDT provider validation, header memory reservation audit, and clock object compilation. Corrective commits are not artificially counted as extra functional milestones. Total accepted 5/20, batch 2 starts 0/5. No physical boot or hardware probe claim.

## Batch 2 / change 6
bf256a2292422cd28debb9631a7ed735c267c79a: move verified clock object compilation before bundle assembly, attempt actual pinned Kbuild clk-mt6768.ko target with strict modpost, ELF/architecture, matching release, original license and OF alias checks for topckgen/infracfg_ao. Include resulting module in a separately labelled probes/ folder of the same verified bundle, not as a boot-time configured module. CI outcome pending. Do not count until complete cumulative run and actual artifact verification. If alias check fails, inspect upstream OF match table and correct only verified metadata. Never suppress missing symbols.

## Next
Verify new CI for bf256a2, then actual clock module, hashes and aliases. Proceed sequentially with pinctrl, PMIC wrapper, MT6358 regulator and MMC driver compatibility; preserve source pins and platform-specific hardware evidence. No changes to charging limits, no flashing, no unsigned boot release. If real prerequisite fails, fix before advancing. Keep five functional milestones for batch 2 with passing evidence, not arbitrary commit count.

# Guide 0016 — CMDQ ownership

Previous [Guide 0015](Guide_0015.md). Strict acceptance remains 7/20. This interval adds one implementation candidate and zero audit commits. No new cumulative acceptance.

- [1beec3ed](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/1beec3ed972f303d8fe7886d8ca80aaa062876d7) [49889172888](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49889172888). CMDQ native Kbuild LD [M] passed with 314 definitions and 136 imports in artifact 17040289130. Module and cumulative validation pending. ZIP SHA256 940fcb77e2206e953249b0990d5fb8d9e30ced8c5d040f3c40c58de46b95b114 and all internal hashes verified. Exact external symbol sets matched the three members.

Preflight [136](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49818193629) predates this batch. Independently checked ZIP 17013265868, all 23 checksum entries and ARM64 Image magic. Next validate modpost with matching config before cumulative acceptance. Keep separate module entry points. No device test or flashable image.

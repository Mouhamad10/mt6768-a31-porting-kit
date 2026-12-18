# Guide 0020 — CMDQ matched kernel linkage

[Previous](Guide_0019.md) · 17 December 2026 · Strict acceptance stays at 7/20. This interval adds one authored and pushed CI implementation, one focused pass pending cumulative acceptance, zero failures and zero newly accepted changes.

[31ad1bbf](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/31ad1bbff6d44d33b9d6492749089b0d44e43307) · [job 153993879863](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49960375187/job/153993879863) · [artifact 17075540610](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49960375187/artifacts/17075540610)

The diagnostic workflow keeps the #136 comparison separate. It built Image and modules from the probe config, compared .config, ran matched MODPOST and linked each .ko through Kbuild. Local synthetic checks rejected wrong vermagic, CRC and dependency metadata. The downloaded ZIP matched SHA256 ad0900121676f6fd14ed8c1c029de882d5395874400d5905605d56d6eddb8fc4 and all SHA256SUMS entries passed. readelf confirmed six AArch64 objects. Image.sha256 records d56ea44ab9d932583a45fa8f8914455a701fbab541bfdc6ce411310b29a8fb47 on the runner. The archive contains the digest only for Image.

Release 6.6.144-4k-g6b8fa3c7e38b-dirty. matched-link.json records iommu_debug 45, irq-dbg 15, mmprofile 43, mtk-smi 61, mtk-smi-dbg 76 and mtk-cmdq-drv-ext 136 versioned imports. SMI debug depends on SMI. CMDQ depends on IOMMU debug, IRQ debug, mmprofile and SMI debug.

Next integrate the provider configuration and linkage against the cumulative preflight kernel itself. Do not reuse probe modules in the boot package. No runtime load, boot or hardware validation. NOT FLASHABLE.

# Guide 0029 — cumulative A315F ARM64 offset

[Previous](Guide_0028.md) · [60d9933e0fcb2de08569165ff621fa4672063112](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/60d9933e0fcb2de08569165ff621fa4672063112) · [Preflight #146](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/50012698424)

One implementation authored and pushed, one accepted for offline placement only. No pending or failed CI changes this interval. Strict total 16/20.

Reused the existing legacy-hint source transformation for A315F. The two pinned reference headers agree. Tests reject absent, duplicate and already modified anchors and zero offset. [Bundle 17099415666](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/50012698424/artifacts/17099415666) verified against sha256:24bae52952bb3ff88e84049bceeef9d51f9e8cf8bee8f8a6013193c7ac708b46 and SHA256SUMS. The resulting 0x40080000 minus 0x80000 is 0x40000000, a 2 MiB aligned base. Disassembly retains the low-bit mask and relocation call. This does not establish actual bootloader placement.

Repeated Guide 0028 private packaging using #146. Two byte-identical 33554432-byte outputs, SHA256 4e1a5be628290a26244248eacca844cbe663999dcd17910eb3115bdcf9fc0181. Recovered exact kernel, DTB, original gzip ramdisk, ARM64 init and stock fstab. Fixed ranges passed. No AVB policy edits. Stock /system expects ext4. No A315G or Android version certification.

Next verify dynamic reservations, boot chain acceptance, module delivery and actual board display and storage paths before any controlled test. No device operation claimed.

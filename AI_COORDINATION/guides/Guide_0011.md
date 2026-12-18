# Guide 0011 — MML composite accepted; cumulative archive gate repaired

Previous: Guide_0010. Scope: A31 Linux 6.6 only. No physical-device result is claimed.

## Strict milestone accounting

- Previously accepted implementation milestones: **5/20**.
- Newly accepted implementation commit: **1** — `bbbe05c55d98ecd184b9c521eab471f2d570af41`.
- Current strictly accepted total: **6/20**.
- CI-only commits `55c51d9b`, `9f4478a9`, `19f7233c`, `d428458c` and `6b2987e1` repair or harden validation; they are not counted as implementation milestones.
- Failed or pending runs remain failed or pending in the historical record. They are not relabeled as successes.

## Accepted implementation

`bbbe05c55d98ecd184b9c521eab471f2d570af41` adds a deterministic MML PQ AEE compatibility transformation. The vendor AEE path is retained when `CONFIG_MTK_AEE_FEATURE` is enabled; otherwise the fault remains visible through `pr_err`. The transformer rejects source drift and double application. Its three focused unit tests pass.

Specific workflow evidence:

- [Run 49642124125](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49642124125) succeeded.
- Artifact `16926798778`, `a31-mml-composite-NOT-FLASHABLE`, ZIP SHA256 `3eb3f5f73999be2ff92221b5305c3c6a8dbb54f5dc9653c8c1c9ad471b4f3846`.
- Downloaded artifact passed every internal `SHA256SUMS` entry. It contains 35 compiled MML objects and an ELF64 AArch64 relocatable `mtk-mml.o` with no duplicate strong definitions.
- The artifact explicitly records `relocatable_composite_link_verified=true`, `full_image_link_verified=false`, and `flashable=false`.

Complete cumulative evidence:

- Historical #130 failed at the intentional raw donor clock ABI quarantine; it remains failed.
- `9f4478a9ef3eaa80c10db67fecd2e67621cc2a00` converted that known incompatibility into an exact, fail-closed quarantine tuple. Any added or removed incompatible symbol fails the gate. The raw donor probe remains outside boot modules.
- #131 and #133 completed all kernel, DT, S2MU106/MUIC/fuel-gauge and clock-probe compilation gates but failed only at GitHub's immediate same-run artifact download (`404 Not Found`). They remain failed.
- `6b2987e1a945261b527a9b307880d1842bc8a8f9` replaced that service-timing dependency with a real local ZIP/unzip/hash/manifest round trip before upload and added a workflow regression test.
- [Cumulative preflight #134 / 49702513166](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49702513166) succeeded with 69 unit tests and every cumulative build gate.
- Integration artifact `16956214362`, ZIP SHA256 `3a3595b6cc44369c06d55842673459d0127e7f75ec2d3dc23318fe25ee029718`, was downloaded after the run. All 22 manifest entries and `SHA256SUMS` passed. `Image` is an ARM64 4K-page kernel image; release is `6.6.144-4k-g6b8fa3c7e38b`.
- `clk-mt6768.ko` is present only under `probes/`, not `modules/`. The artifact remains `flashable=false` and `physical_boot_verified=false`.

## Boundary and next action

This accepts native MML **relocatable composite compilation/linkage only**. It does not prove full-Image MML linkage, CMDQ/SMI/MMQoS closure, display registration, panel operation or physical boot. The next coherent batch should close MML's actual full-Image provider dependencies or continue the already-evidenced boot-critical provider path, with focused tests followed by the same cumulative acceptance gate. Do not publish or flash the integration bundle.

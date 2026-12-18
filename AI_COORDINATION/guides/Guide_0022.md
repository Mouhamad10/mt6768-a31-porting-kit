# Guide 0022 — combined offline module order

17 December 2026 · [Previous](Guide_0021.md) · [afcecc36409b97895771a0a2e9815bb22ddc9bf6](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/afcecc36409b97895771a0a2e9815bb22ddc9bf6) · [Preflight #138](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49976526213) · [Bundle 17082312307](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49976526213/artifacts/17082312307)

One authored and pushed implementation this interval, one accepted, zero failed or pending. Strict total 9/20. The regression test covered missing and duplicate rows, missing providers, unknown dependencies and cycles. Full preflight passed with depmod and modprobe --show-depends for every staged module. Downloaded ZIP digest sha256:3708a8fd47a17ae0860bc13697cb88cc79c8d7a9412b19082d8eec4efd26b4a7 matched and all SHA256SUMS passed. Inspected modules.load and staging-modules.dep for all eleven entries including notifier before MUIC core and SMI before SMI debug before CMDQ.

The extra/ paths describe temporary depmod staging. Regenerate indexes against the actual target layout. Next inspect A315F first-stage init and module location, reconcile storage provider requirements and validate a ramdisk round trip before packaging. No runtime load or device boot tested.

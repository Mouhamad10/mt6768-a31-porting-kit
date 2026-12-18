# Guide 0013 — All measured DRM provider imports closed

Previous: Guide_0012. Scope: A31 Linux 6.6 only. No physical-device result is claimed.

## Strict milestone accounting

- Strictly accepted implementation milestones remain **6/20**.
- Commits `1b4b76be`, `b6409256` and `0755c41b` are CI/integration work. They are not counted as completed device implementation milestones without a complete cumulative A31 preflight and relevant integrated artifact gate.
- [Run 49811346023](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49811346023) remains failed. The corrected result is recorded separately.

## Final native provider compilation

The first run preserved three real incompatibilities: disabled MMQoS declarations selected inline stubs, forced IOMMU includes preceded its `pr_fmt`, and ACK's SIP header omitted the MT6768 IRQ command. `b64092564f7d483401aebc8662db84c49f71946d` binds only the affected units to their pinned native feature/header ABIs without disabling compiler diagnostics.

- [Run 49812216834](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49812216834) succeeded.
- Artifact `17006937430`, `a31-drm-final-providers-NOT-FLASHABLE`, ZIP digest `sha256:6beb631f39b0eb0562f5ec3b596464ea220969f4cb7fc7356cfa8f9fce2b5aea`.
- External artifact download passed every internal `SHA256SUMS` entry.
- Four pinned native ARM64 objects define all six previously missing providers: three MMQoS HRT exports plus the IOMMU fault callback, MMDVFS trace provider and IRQ status provider.

## Post-provider closure

- `0755c41bea42249b967be62aa67bcb25e5907a20` adds the four verified native objects to the same offline dependency model used for DRM, MML and system heap.
- [Run 49812813120](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49812813120) succeeded.
- Artifact `17006229476`, `a31-drm-post-final-providers-NOT-FLASHABLE`, ZIP digest `sha256:f6dd99c968db96a7b492ac860e726b189962c24edf1530e08479c11d659ce446`; internal hash passed.
- Across 20 relocatable provider/composite objects, the audit measured 869 unique imports, **zero pending ACK helpers**, **zero transitive missing symbols**, **zero global-but-unexported requirements**, and **zero baseline export collisions**.

## Remaining full-link blocker

Zero missing imports is not a successful full link. The object set still contains independent module entry points (`init_module`, `cleanup_module`) and duplicate `mtk_smi_golden_set` / `smi_ut_dump_get` definitions contributed by SMI diagnostic compatibility paths. These objects must be arranged through their native Kbuild module/built-in topology, not concatenated as arbitrary standalone modules.

Next: derive the exact owner/config guards for the two SMI helper collisions, retain one real provider, and create an integrated Kbuild link target that excludes per-module entry collisions by construction. Only after that focused gate and a passing cumulative A31 preflight may a new implementation milestone be counted. All artifacts remain non-flashable.


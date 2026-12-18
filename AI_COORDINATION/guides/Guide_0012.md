# Guide 0012 — Native system-heap composite and measured DRM closure

Previous: Guide_0011. Scope: A31 Linux 6.6 only. No physical-device result is claimed.

## Strict milestone accounting

- Strictly accepted implementation milestones remain **6/20**.
- Commits `b25aca9f`, `2b3d5474`, `96ccc331` and `7737bb28` are CI/integration work and are not counted as device implementation milestones.
- The failed system-heap runs remain failed in the historical record. Only the corrected integrated result below is accepted as build evidence.

## Verified native system-heap composite

- Initial [run 49754659520](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49754659520) failed because the external Kbuild target was not selected. `2b3d5474a8097a101ca543a0876d1ac1f77d77bc` enabled `CONFIG_DEVICE_MODULES_DMABUF_HEAPS_SYSTEM=m` for the isolated target.
- Corrected run `49809068126` then exposed a real include-order problem: `mtk_page_pool.c` selected ACK's generic memory-port binding and therefore lacked `MTK_M4U_DOM_NR_MAX`. `96ccc3313a879e6a5de86df82b34fed6d8f7a917` makes every heap constituent use the pinned MT6768 memory binding.
- [Run 49809599310](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49809599310) succeeded. Artifact `17005449312`, `a31-system-heap-composite-NOT-FLASHABLE`, has ZIP digest `sha256:34326a22041c433a8721685646b318e4ec480f608ac9641fe7fef662fa98d056`.
- The downloaded artifact passed every internal `SHA256SUMS` entry. Kbuild produced five ARM64 constituents and the native `system_heap.o` relocatable composite. All 13 expected system-heap provider symbols are defined. Its only undefined symbol absent from the baseline exported-symbol set is generated module metadata `__this_module`.

## Measured DRM dependency reduction

- `7737bb28e768e640f815d6b95b311d29298c5189` replaces the isolated `mtk_system_heap.o` in the dependency model with the actual five-object Kbuild composite.
- [Run 49810452200](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49810452200) succeeded. Artifact `17007125670`, `a31-drm-post-system-heap-NOT-FLASHABLE`, has ZIP digest `sha256:ee661d3680005d431b10b7e946dfd3ea4c427745b1dc8f8b1aa773b33aad8136` and passed its internal hash manifest.
- The unresolved transitive provider set fell from **24 to 6**: `ftrace_record_opp_v1`, `mt_irq_dump_status`, `mtk_iommu_register_fault_callback`, `mtk_mmqos_get_hrt_ratio`, `mtk_mmqos_set_hrt_bw`, and `mtk_mmqos_unregister_hrt_sysfs`. Every one has an exact provider in the pinned MT6768 tree.
- No baseline export collision was introduced. The audit did expose strong-definition collisions between independently linked module composites (`init_module`, `cleanup_module`) and two SMI diagnostic helpers. These must be resolved by the real Kbuild/module topology before any full-Image link claim.

## Boundary and next action

This proves native ARM64 relocatable system-heap compilation and an offline symbol-closure reduction only. It does not prove full-Image DRM linkage, display registration, panel operation, physical boot or flashability. The next coherent step is to build the six pinned providers through their native Kbuild ownership, then recompute collisions and unresolved imports before attempting an integrated link. A complete cumulative A31 preflight remains required before any new implementation milestone can be counted.


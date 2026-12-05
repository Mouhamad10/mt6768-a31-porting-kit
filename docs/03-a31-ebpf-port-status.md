# A31 eBPF port: source-backed gap analysis

**Status: NOT COMPLETE — no kernel BPF backport is certified by this document.**
This file records a reproducible source comparison so that later patches are based on exact target and donor trees, rather than copying a newer `kernel/bpf` directory wholesale.

## Exact source baselines inspected

| Role | Repository/ref | Kernel Makefile version | BPF Makefile blob |
|---|---|---:|---|
| Target A31 stock baseline | `Mouhamad10/SM-A315F` `A315FXXS5DXB1` | 4.14.186 | `c06336e079e4ddeeb1ea7fa5e06198de1e43a0d3` |
| Donor MT6768 | `Mouhamad10/kernel_samsung_mt6768-lucreticus` `bpf-5.4-phoenix` | 4.14-era vendor tree | `b0d78bc0b1979b2fb4ce70bb57e8b518575f0c68` |
| Donor MT6768 | `Mouhamad10/kernel_samsung_mt6768-lucreticus` `bpf-5.10-phoenix` | 4.14-era vendor tree | `c1b9f71ee6aac480d935f2301d339765e301361d` |
| Donor MT6768 | `Mouhamad10/kernel_samsung_mt6768-lucreticus` `r1-Armaros` | 4.14-era vendor tree | `c1b9f71ee6aac480d935f2301d339765e301361d` |

The A31 baseline Makefile reports `VERSION=4, PATCHLEVEL=14, SUBLEVEL=186`. The kit's kernel guide documents the daily-driver A31 kernel as 4.14.186 and the Lucreticus donor as 4.14.357 with an eBPF backport set. This is **not** a 4.14-to-5.10 kernel conversion.

## Directly observed source delta

The A31 `kernel/bpf/Makefile` builds the classic 4.14 set:
- core, syscall, verifier, inode, helpers, tnum;
- hash/array/per-CPU/LRU/LPM/map-in-map maps;
- local storage, BTF, disassembler;
- devmap, cpumap, offload, stackmap and cgroup support under their existing Kconfig guards.

The Lucreticus 5.10-phoenix Makefile additionally wires these source units:
- `bpf_iter.o`, `map_iter.o`, `task_iter.o`, `prog_iter.o`;
- `queue_stack_maps.o`, `ringbuf.o`;
- `bpf_inode_storage.o` under BPF_LSM;
- `trampoline.o`, `dispatcher.o`;
- `bpf_local_storage.o`, `net_namespace.o`;
- `reuseport_array.o` under INET;
- `sysfs_btf.o` under SYSFS + DEBUG_INFO_BTF;
- `bpf_struct_ops.o`, `bpf_lsm.o` under BPF_JIT / BPF_LSM;
- `preload/` under BPF_PRELOAD.

The Lucreticus 5.4-phoenix Makefile is a smaller intermediate set: it adds queue/stack maps and reuseport array (and conditional XDP socket map support), but does not wire the full iterator/ringbuf/trampoline/dispatcher/LSM/preload set above. This establishes that the Lucreticus branches are not interchangeable donor snapshots.

The A31 `kernel/bpf/verifier.c` is missing the newer BTF-ID and BPF-LSM verifier integration visible in the Lucreticus 5.10-phoenix source. The Lucreticus verifier includes `linux/bpf_lsm.h` and `linux/btf_ids.h`, and its verifier-op table uses the newer three-argument `BPF_PROG_TYPE(_id, _name, prog_ctx_type, kern_ctx_type)` and `BPF_LINK_TYPE` registration model; A31 still uses the older two-argument program-type and map-type table. This is an API/registration dependency, not a safe one-file cherry-pick.

The donor `net/core/filter.c` also includes networking/BPF APIs absent from the A31 file, including BTF IDs, XDP socket, IPv6/FIB/flow dissector, TLS and additional socket/network integration. Therefore a broad donor copy of `filter.c` is explicitly unsafe without a dependency-ordered networking backport and target build.

## A31 configuration constraints confirmed from target defconfig

The target `arch/arm64/configs/a31_defconfig` (blob `9849f31fc26d57dd1ecb7fd448ad83d182d6a98b`) currently sets:
- `CONFIG_CGROUP_BPF=y`
- `CONFIG_BPF=y`, `CONFIG_BPF_SYSCALL=y`
- `CONFIG_BPF_JIT=y`, `CONFIG_BPF_JIT_ALWAYS_ON=y`
- `CONFIG_NET_CLS_BPF=y`
- `CONFIG_BPF_EVENTS=y`
- `CONFIG_FTRACE=y`, but `CONFIG_FUNCTION_TRACER` is disabled
- `CONFIG_NET_ACT_BPF` is disabled
- `CONFIG_BPF_STREAM_PARSER` is disabled

Consequences:
- Since `BPF_JIT_ALWAYS_ON=y`, verifier acceptance is not sufficient: the ARM64 JIT must correctly emit code for every instruction accepted by the verifier. Keep JIT and interpreter behavior aligned in tests; do not make a feature available in the verifier while leaving the arm64 JIT incomplete.
- The donor's trampoline/dispatcher/struct_ops wiring cannot be enabled blindly. The target has function tracing disabled, so the required ftrace/trampoline prerequisites must be audited and intentionally configured before importing these features.
- `NET_CLS_BPF` is enabled, which is directly relevant to the observed `schedcls_tether_downstream6_ether` program. `NET_ACT_BPF` being disabled is a separate capability and should not be switched on without proof that the userspace program set requires it.
- Existing `CGROUP_BPF` and BPF events are already enabled; the missing capability is not simply “BPF disabled”.

Target UAPI registration also confirms legacy map/program support (including sched_cls, cgroup, sockmap/sockhash and SK_STORAGE), but the inspected A31 UAPI does not declare `BPF_MAP_TYPE_RINGBUF`. The missing ringbuf implementation is therefore both a kernel object gap and a userspace-visible UAPI gap, not merely a Makefile omission.

## Required dependency groups (do not cherry-pick by filename)

1. **Verifier + UAPI + BTF registration:** `include/uapi/linux/bpf.h`, `include/linux/bpf.h`, `include/linux/bpf_types.h`, `include/linux/bpf_verifier.h`, `kernel/bpf/{verifier,tnum,btf,syscall,helpers,disasm}.c`. Keep the ARM64 JIT path and confirm all instruction encodings/zero-extension behavior for arm64. Do not import ARM32 or x86-only JIT changes.
2. **Maps:** ring buffer, queue/stack maps, map-in-map, local storage, per-CPU and LRU support, with locking, mmap, RCU, memory accounting and syscall attribute dependencies.
3. **Networking:** `net/core/filter.c`, `include/linux/filter.h`, `include/net/*bpf*`, `net/{core,ipv4,ipv6}`, cgroup hooks, skbuff helpers, netlink and socket APIs. This group is directly relevant to Android tethering, tc/schedcls, CLAT and netd programs.
4. **JIT/trampoline/dispatcher:** ARM64 JIT implementation and BPF JIT hardening/cache-flush requirements. Do not enable trampoline/dispatcher/struct_ops merely because the donor Makefile lists them; their architecture and ftrace prerequisites must be satisfied.
5. **Optional subsystems:** iterators, BPF LSM, struct_ops, preload and sysfs BTF are separate features. Only enable if the Android userspace actually requests them and target kernel prerequisites exist.

## What this means for the Android 17 boot failure

The kit's recorded boot trace shows the non-optional `schedcls_tether_downstream6_ether` program failing to load, followed by `bpfloader` exiting and init rebooting due to `reboot_on_failure`. The separate CLAT coordinator abort is consistent with unavailable tethering/CLAT BPF state. The init-RC stopgap only removes the reboot policy; it does not implement the missing verifier, map, helper, or networking features.

A successful image build, a host-side BPF object compilation, or a successful kernel link does not prove the target program loads. The required acceptance test is to capture the exact failing program/object and verifier log, load it on the built A31 kernel, and then test IPv4/IPv6 connectivity, tethering downstream/upstream, per-UID accounting and CLAT.

## Hard gates before calling the port complete

- [ ] Pin immutable source commit SHAs for target A31 and the selected Lucreticus donor (branch names alone are not enough).
- [ ] Generate a full file-level and symbol/API dependency diff for BPF, UAPI, networking, cgroup, tracing, perf and ARM64 JIT.
- [ ] Derive the minimum required feature set from the actual Android 17 BPF ELF objects and verifier logs; do not target all of 5.10 BPF blindly.
- [ ] Backport in dependency-ordered, reviewable commits with upstream provenance and A31-specific adaptations.
- [ ] Build the exact A31 defconfig with BPF/JIT/cgroup/network configuration and warnings enabled; retain complete logs.
- [ ] Run kernel BPF selftests relevant to the imported features, plus verifier negative tests and ARM64 JIT/interpreter equivalence checks.
- [ ] Boot on the A31 and load the exact Android 17 BPF programs; retain verifier logs and `bpftool feature`/map/program evidence.
- [ ] Validate tethering, CLAT, IPv4/IPv6, firewall and network statistics on-device.
- [ ] Keep the init-RC stopgap optional and clearly labelled degraded mode; remove it from the certified path only after BPF loading succeeds.
- [ ] Update this document with exact commit IDs, test artifacts and device results. Until all gates pass, BPF status remains **INCOMPLETE**.

## Important non-goals

- Do not replace the A31 4.14 kernel with a 5.10 kernel as a shortcut.
- Do not replace the entire A31 BPF or networking directories with Lucreticus files.
- Do not enable every donor Kconfig option without tracing dependencies and runtime demand.
- Do not claim 100% completion from static comparison or GitHub Actions compilation alone.


## Follow-up: immutable 5.4-era donor audit (2026-12-05)

The donor branch was rechecked against GitHub, including its actual Makefile and path history.
The name **`bpf-5.4-phoenix` describes the BPF backport generation, not a Linux 5.4 kernel**:
its Makefile is Linux **4.14.356-openela**. The A31 target remains Linux **4.14.186**.

Pinned refs for this audit:
- A31 target: `Mouhamad10/SM-A315F`, `A315FXXS5DXB1` at `66a5095b691ea5df4c416eedc6fa11890e6ce622`.
- MT6768 donor: `Mouhamad10/kernel_samsung_mt6768-lucreticus`, `bpf-5.4-phoenix` at `d90c09ebf7d4793ebf728ede91ce3994c75f5799`.
- The donor's BPF Makefile blob is `b0d78bc0b1979b2fb4ce70bb57e8b518575f0c68`; target BPF Makefile blob is `c06336e079e4ddeeb1ea7fa5e06198de1e43a0d3`.
- Target ARM64 JIT blob: `a5301c5d26066306fbc62eb4785c3d12552ddfed`; donor ARM64 JIT blob: `2c4476f86e70afd078995c1d8424ce6fdc3983e5`.

### What the 5.4-era donor actually contributes

The donor BPF Makefile adds or conditionally wires:
- `queue_stack_maps.o` (queue and stack maps);
- `reuseport_array.o` under `CONFIG_INET`;
- `xskmap.o` under `CONFIG_XDP_SOCKETS`;
- `sysfs_btf.o` under `CONFIG_SYSFS && CONFIG_DEBUG_INFO_BTF`.

The donor UAPI also carries JMP32 and a substantially expanded helper/context ABI. Its history identifies candidate upstream/backport units, including:
- `15b159158b730f3076350c2d7511c913deaf4540` — JMP32 instruction class;
- `eed675427e5ab49ee5d994cf46e4a259868c07e2` — queue/stack maps;
- `e5cdb38a5696d345d85284dda77dd85932b2d16e` — XSKMAP;
- `e897c18cc28b5f779251a946e07bbcf9c4867c88` — cgroup storage;
- `51ebd4342f36b95f1138c757b8de5a0e7d0b0a61` — BTF;
- `d1b4f88bed0c49d6eee1f89134e644745479478f` — BPF socket local storage;
- `f1609e0918efd32de05c9c04d6ca2f32c7e1b6fb` — reuseport sockarray.

These are **donor-history candidates, not a pre-approved cherry-pick list**. The commits are interdependent and may already be represented in the donor snapshot; each must be checked against the A31 parent tree and its prerequisite commits before applying.

### Important negative finding

The 5.4-era donor does **not** provide the later ring buffer, BPF iterators, trampoline, dispatcher, struct_ops, or BPF LSM stack present in the 5.10-phoenix donor. Therefore it cannot satisfy a requirement for those facilities merely by selecting this branch. Do not claim ringbuf support from this donor.

The A31 target has a BPF_JIT_ALWAYS_ON configuration. Any imported instruction or verifier capability must have a matching, correct ARM64 JIT implementation. A UAPI constant or verifier acceptance alone is not sufficient. In particular, JMP32 must be traced through verifier decoding, ALU/JMP handling, branch-offset calculation, JIT emission, and JIT tests before being enabled.

### Porting decision

Use the 5.4-era branch as the **first compatibility donor** for the narrow Android tethering/netd feature set, not as a wholesale BPF subsystem replacement. Keep 5.10-only features out of scope unless the actual Android 17 BPF objects prove they are required. The exact non-optional failing program remains `schedcls_tether_downstream6_ether`; obtain its object, map declarations, helper calls, instruction set and verifier log before deciding which donor features are mandatory.

**Implementation status remains INCOMPLETE:** this follow-up is source provenance and dependency triage only. No kernel source file was modified, no A31 kernel was built, and no on-device BPF program was loaded by this documentation change.

# MT6768 / Galaxy A31 (SM-A315F) Porting Kit

[A315F #146](AI_COORDINATION/guides/Guide_0029.md) passed ARM64 header alignment and private Boot V2 round trip. Physical placement, AVB and Android compatibility unverified. DO NOT FLASH.

[A31 CMDQ ownership](https://github.com/Mouhamad10/mt6768-a31-porting-kit/blob/a31-6.6-bringup/AI_COORDINATION/guides/Guide_0018.md) — Native IOMMU debug requires MTK_IOMMU_MISC. MODPOST and device testing remain pending.

A31 Linux 6.6 — [CMDQ evidence](https://github.com/Mouhamad10/mt6768-a31-porting-kit/blob/a31-6.6-bringup/AI_COORDINATION/guides/Guide_0017.md). Artifact 17041103668 confirms four direct CMDQ providers and the SMI dependency of SMI debug. Module and cumulative validation pending. No physical boot evidence. NOT FLASHABLE.

A31 Linux 6.6 — [CMDQ evidence](https://github.com/Mouhamad10/mt6768-a31-porting-kit/blob/a31-6.6-bringup/AI_COORDINATION/guides/Guide_0016.md). CMDQ native Kbuild LD [M] passed with 314 definitions and 136 imports in artifact 17040289130. Module and cumulative validation pending. No physical boot evidence. NOT FLASHABLE.

A31 Linux 6.6 — [CMDQ evidence](https://github.com/Mouhamad10/mt6768-a31-porting-kit/blob/a31-6.6-bringup/AI_COORDINATION/guides/Guide_0015.md). Relocatable ARM64 CMDQ link passed with all three private references resolved. Artifact 17040329674 passed ZIP and internal hashes. Native module build remains pending. No physical boot evidence. NOT FLASHABLE.

A field guide and toolbox for **kernel and GSI porting** on the **MediaTek MT6768 (Helio P65)**,
targeting the **Samsung Galaxy A31 (SM-A315F)**. It collects the parts that are hard to find and
hard to re-derive: a **crash database** from real boots, a **data-safe test method**, the **A31
patch stack**, build configs, a growing **evidence-driven GSI porting engine**, and ready-to-use
**Magisk modules**.

Historical kernel/bring-up work in this repository includes a One UI 8 (Android 16) port
(UN1CA) on the **stock Android 12 vendor** (`A315FXXS5DXB1`). The current GSI Port Engine is a
separate, evolving system-image workflow; its current behavior and limits are specified in
[Current GSI Port Engine contract](#current-gsi-port-engine-contract-authoritative-as-of-2026-12-04). The guiding rule throughout:
**the kernel adapts to the stock vendor's 4.14 ABI — the vendor partition is never patched; vendor
tweaks are done with a Magisk overlay instead.** (One narrow exception: the
[GSI vendor fstab patcher](tools/patch_vendor_fstab.sh) flips a `nofail` flag on a partition
*you've already removed from the layout* — see [`crash-database.md#5`](bring-up/crash-database.md).
That's fixing a self-inflicted boot-blocker from the GSI pairing itself, not a stock-vendor
behavior change, so it doesn't fit the Magisk-overlay model the rest of this kit uses.) The system-image workflow now has one explicitly guarded **vendor bridge patch**: it creates a separate writable copy of the published SM-A315G Lumi comparison image and copies `etc/media_profiles_V1_0.xml` to `etc/media_profiles_vendor.xml` only when the exact GSI property `media.settings.xml=/vendor/etc/media_profiles_vendor.xml` is present, the destination is absent, and the donor XML parses. The original donor image is never modified; the patched artifact is emitted only when this mutation actually occurs and is always labeled **SM-A315G comparison-only**, never an SM-A315F flash image. No generic fstab, VINTF, HAL, ELF or SELinux edits are inferred from a donor. To produce an SM-A315F vendor image, the workflow still requires the exact A315FXXS5DXB1 vendor/ODM source and its partition-layout evidence.

> Maintained by [@Mouhamad10](https://github.com/Mouhamad10). If you are porting another MT6768
> device, the bring-up method and crash database transfer almost directly; the device-specific
> drivers (touch, PMIC, panel, cameras) are what you swap.

## What's in here

| Path | What it is |
|---|---|
| [`docs/`](docs/) | Device facts, the kernels and their sources, mainline/GKI status, build environment |
| [`bring-up/`](bring-up/) | **The crash database**, the recovery-safe test method, the 4G/modem investigation, the exFAT/sdfat fix |
| [`patches/`](patches/) | The A31 patch stack (29 patches) on top of the 4.19 `fire` base |
| [`configs/`](configs/) | `a31_defconfig` + the fragment |
| [`tools/`](tools/) | Boot-image/DT tools; bounded GSI ZIP/TAR/7z intake with exact member selection and Zstandard; OTA payload and raw/sparse dynamic-super LP extraction; guarded bpfloader boot-loop stopgap; read-only system_ext merge audit; tree metadata verification; Port Engine and vendor fstab/sepolicy helpers |
| [`gsi/`](gsi/) | 20-stage compatibility inventory, A31 target profiles, historical patch knowledge and pinned external-tool manifest |
| [`flashable/`](flashable/) | [TWRP-flashable zip](flashable/README.md) that disables a stale vendor fstab entry on an already-flashed `/vendor`, no re-flash needed |
| [`magisk/`](magisk/) | Touch watchdog and LTE-guard modules (no kernel change needed) |
| [`roadmap/`](roadmap/) | Feature targets: KernelSU, fast charge, NetHunter, EROFS, Windows-on-ARM drivers, 5.10 GKI |

## 🚨 MASTER EXECUTION PLAN — A31 One UI 9.5 / Android 17 GSI (HIGHEST PRIORITY)

This plan governs all remaining GSI work. It takes precedence over historical roadmap notes and generic audit-only workflows.

### Non-negotiable execution rules
- **System-only:** modify the extracted GSI `system` tree only. Do not change kernel source, kernel config/defconfig, boot image, DTB/DTBO, vendor, ODM, or firmware.
- **No speculative edits:** every replacement, addition, deletion, init/SELinux/linker change must have a concrete failing dependency, boot log, ABI match, or reproducible test. Never delete files to reduce image size.
- **Backups:** create one verified before-image backup for each file actually changed, then verify the after-image hash. No bulk or unrelated backups.
- **APEX integrity:** do not rewrite signed APEX/CAPEX payloads. Any APEX-contained fix requires a separately valid, signed replacement payload; otherwise treat it as blocked.
- **No false success:** inventory, a proposed patch, or CI success is not an applied repair or a physical-device boot result.
- **Build outputs:** retain both EROFS LZ4 and LZ4HC output modes. System capacity is evaluated later against the operator's 5.9 GB target; do not shrink System by deleting components.

### Ordered repair phases

| Priority | Phase | Required work | Exit gate |
|---|---|---|---|
| **1 — NOW** | **BPF / eBPF userspace compatibility** | Resolve the actual loader/init path; correlate each System and networking-APEX BPF object with the exact booted kernel's program types, attach types, map types, helpers, BTF/CO-RE and verifier support; make only safe System-side loader/object/service changes. Preserve required netd, tethering, IPv4/IPv6 and CLAT behavior where the kernel supports it. | No fatal loader loop; every retained critical object has proven compatibility or a documented, tested optional/degraded path; boot and networking tests recorded. |
| 2 | HAL integration | Compare System HAL clients and libraries against the exact A315F vendor plus the Lumi comparison donor. Add/replace only ABI-compatible missing libraries and required init/service/permission glue; verify ELF dependencies and service startup. | No unresolved required HAL dependency; ABI, service and permission checks pass. |
| 3 | ELF / dynamic linker | Resolve actual DT_NEEDED, SONAME, ELF32/64, symlink, linker-config and APEX namespace failures across System, System_ext, Product, APEX and the target vendor. Patch only proven mismatches. | No unresolved required dependency or namespace failure in the target runtime set. |
| 4 — DEFERRED | VINTF | Reconcile framework matrices with the exact target vendor manifest. The known target-level mismatch must be solved using a real compatible matrix/donor; never invent a level or rewrite the vendor manifest to silence validation. | Exact vendor/framework compatibility validation passes. |
| 5 | System capacity | Rebuild and measure the final image against **5.9 GB**. Keep functionality intact; no size-driven deletion. | Actual output size and target logical partition capacity are both verified. |
| 6 | Final integration / boot | Produce both LZ4 and LZ4HC EROFS images, verify metadata and filesystem integrity, then perform controlled A31 boot and function tests. | Real device boot evidence and subsystem results recorded; no CI-only boot claim. |

### Phase 1 execution record — BPF (2026-12-05)

**Completed safe System-side work / confirmed state**
- The real-GSI Run 153 compatibility report found **37 BPF ELF objects** in the System tree, including modern `kprobe`, `tp_btf`, iterator, raw-tracepoint and networking program sections. These are not interchangeable with ordinary files: removing them blindly can break platform accounting, networking or diagnostics.
- The same report found the effective init declaration in `system/etc/init/netbpfload.rc`: `service bpfloader /system/bin/false`. The legacy loader is already deliberately disabled in this input. Therefore the existing guarded `bpfloader_boot_patch.py` correctly has nothing to change in that service; re-enabling it or editing unrelated init services would be unsafe.
- The guarded stopgap remains in the image workflow for inputs where a real `bpfloader` service has `reboot_on_failure`; it changes only that directive, keeps a verified per-file backup, and explicitly warns that eBPF-backed tethering/CLAT may be degraded. It does not claim to repair eBPF.
- No System BPF object or signed APEX payload was modified. No kernel change was made.

**Target-kernel source evidence added (read-only; no kernel files changed)**
- Compared against `Mouhamad10/SM-A315F` branch `a31-bpf-5.4-port` at `4ccfe6cb78bd94804126eababe402cdc8f3ae0ab`; tracked A31 defconfig: `arch/arm64/configs/a31_defconfig` (`9849f31fc26d57dd1ecb7fd448ad83d182d6a98b`).
- Defconfig enables `CONFIG_BPF_SYSCALL`, `CONFIG_CGROUP_BPF`, `CONFIG_BPF_EVENTS`, `CONFIG_NET_CLS_BPF`, and `CONFIG_BPF_JIT`; it explicitly disables `CONFIG_KPROBES` and `CONFIG_NET_ACT_BPF`.
- That branch's BPF UAPI does **not** define `BPF_PROG_TYPE_TRACING`, `BPF_PROG_TYPE_FUSE`, `BPF_PROG_TYPE_SYSCALL`, `BPF_TRACE_RAW_TP`, `BPF_TRACE_ITER`, `BPF_MAP_TYPE_RINGBUF`, or `BPF_MAP_TYPE_STRUCT_OPS`. It does define `BPF_PROG_TYPE_RAW_TRACEPOINT`.
- Cross-correlating the Run 153 System inventory shows incompatible System sections: 15 `tp_btf/*`, one `iter/*`, one `fuse/*`, one `kprobe/*`, and the `syscall` program in `wakeupsourcesIter.bpf`. The kprobe section is additionally blocked by `CONFIG_KPROBES=n`. Mixed objects such as `cpustats.bpf` also contain a `skfilter/*` program, so deleting the whole object would discard a potentially supported program.
- This is sufficient to reject a blanket re-enable of the platform loader. It is **not** sufficient to claim that all remaining programs load: the tracked defconfig is not a captured `.config` from the booted handset, and helper/verifier/BTF runtime behavior still needs validation.

**Phase 1 engineering changes**
- `tools/bpf_system_audit.py` now recognizes Android's actual section aliases (`schedcls`, `skfilter`, `raw_tp`, `tp_btf`, `iter`, `fuse`, and unprefixed cgroup socket-address sections), uses non-truncated ELF section names, and compares requirements against a supplied target config.
- Added `tools/bpf_boot_chain_audit.py` to inspect the System init chain, bpfloader/netbpfload service commands, executable presence, netd service and BPF property waits.
- The GSI workflow now checks out the A31 BPF source read-only and captures the exact BPF objects, relevant init RC files, loader/netd binaries and machine-readable reports in a small evidence artifact. This is designed to establish whether a selective System-only repair is safe before changing object files or loader policy.
- Both new BPF test suites and the complete Port Engine validation passed on commit `0aaa5866821ccb7db18701212ca5c34243839d5f`.


**Latest end-to-end verification — Run 47521504743 (2026-12-05, commit 557b1c0b9cbbae53c904844ecfb0f629be555e3c)**

- The workflow completed successfully, and the earlier evidence-packaging permission failure is fixed: after the read-only APEX extraction/audits, ownership is normalized before the unprivileged evidence packager runs. The run collected **236 BPF evidence files**. This is a tooling/packaging success, not a BPF compatibility pass.
- The expanded scan found **47 BPF ELF objects: 37 in System and 10 in the Tethering APEX**. Static A31 source comparison remains **INCOMPATIBLE_STATIC_REQUIREMENTS**. Missing UAPI program types include **BPF_PROG_TYPE_FUSE**, **BPF_PROG_TYPE_SYSCALL**, and **BPF_PROG_TYPE_TRACING**; missing attach types include **BPF_CGROUP_INET_SOCK_RELEASE**, **BPF_TRACE_ITER**, and **BPF_TRACE_RAW_TP**. The tracked defconfig reports **CONFIG_KPROBES=n** and **CONFIG_NET_ACT_BPF=n**; **CONFIG_DEBUG_INFO_BTF** is unknown because this is not a captured running-kernel config. Several required helper prototypes and map metadata also remain unresolved by static inspection.
- The 10 networking-APEX objects have no global loader-version metadata in the inspected payload, so the audit cannot certify any as active for the 5.4.186 / loader-v47 compatibility profile. This is a metadata/compatibility blocker, not permission to delete those objects.
- The init-chain audit confirms **bpfloader** still points to **/system/bin/false**; the Tethering APEX has a real **mdnsd_netbpfload** service, while **netbpfload.rc** waits for **bpf.progs_loaded=1** before starting **netd**. No setter for that property was found in the scanned init files. Runtime service execution and netd startup are therefore **not proven**. The guarded stopgap made no change because the legacy service has no **reboot_on_failure** directive to patch.
- **Actual System-tree repairs applied in this run:** (1) repaired the malformed closing/leading markup in the two Samsung default-permission XML files for **com.samsung.android.simagent** and **com.samsung.petservice**, each with a per-file backup and before/after SHA-256; (2) removed only the duplicate **system_ext** prefix from **init.svc.vendor.wvkprov_server_hal** in **system_ext_property_contexts**. The distinct vendor property definition, vendor service, and vendor files were left untouched. The property-context post-audit reports no duplicate/conflict and no parse errors.
- The combined SELinux CIL compiled successfully with **secilc** at policy version 31, but the kernel policy version was an explicit fallback/assumption, not runtime evidence. The rebuilt EROFS image passed **fsck.erofs**; the post-build metadata comparison passed with **8,147 expected / 8,147 actual entries**, no missing/extra/changed entries, and matching hard-link groups.
- This run produced **LZ4HC level 12 only**: **4,556,623,872** bytes (SHA-256 **0f26ef09b78578ad283fe810d236039d9e38e84adda94ddeb2a155efe154384b**). The exact stock FUS LP reference gives a current System limit of **4,282,175,488** bytes, so this image is **274,448,384 bytes oversized for the stock System partition**. The stock main-group headroom is **589,725,696** bytes; an aligned resize candidate for this image fits that static group and would leave **314,789,888** bytes, but live-device LP metadata and active partition geometry have not been checked. The user's 5.9 GB target is not established by this stock FUS reference; do not claim flash-fit or flash readiness. No boot test was performed.
- The HAL/ELF report in this run is inventory-only; no HAL library was copied or replaced. No VINTF, kernel, vendor, ODM, firmware, or signed APEX payload was changed. No files were deleted to reduce image size.

**Remaining Phase 1 blocker (must not be papered over)**
- The report does not contain the exact configuration and runtime verifier/helper/BTF evidence for the kernel that will actually boot this GSI. A defconfig or donor source tree alone cannot prove runtime support.
- Consequently, selectively replacing or disabling the 37 objects is not yet justified. A System image cannot add missing kernel BPF program types, helpers, map types, verifier logic or BTF support.
- Phase 1 is **SAFE-BOOT PATH COMPLETE; BPF FEATURE COMPATIBILITY NOT CERTIFIED**. It may be closed fully only after the exact boot-kernel evidence is correlated with each object and any resulting System-only patch is tested. Do not advance by pretending the kernel gap is fixed.

**Evidence:** Run 153 compact audit artifact (`a31-system-audit-reports`); `compat-report.json` Stage 2 and Stage 7. The report records the 37-object inventory and the disabled loader declaration. AOSP's loader semantics also distinguish optional from non-optional programs: failed optional programs may be skipped, while critical/non-optional failures can terminate loading. See the Android BPF loader documentation and AOSP `Loader.cpp` before changing loader policy.

---

## A31 eBPF port status

The source-backed comparison of the A31 4.14.186 BPF implementation against the Lucreticus 5.4/5.10 donor branches, including dependency groups and mandatory build/device acceptance gates, is maintained in [`docs/03-a31-ebpf-port-status.md`](docs/03-a31-ebpf-port-status.md). **The eBPF kernel backport is not yet certified complete**; the bpfloader init-RC change is only a boot-continuation stopgap.

## Source trees (full kernel sources, hosted separately)

This kit holds the **patches and documentation**, not gigabytes of upstream source. The full trees:

| Kernel | Base | Repo |
|---|---|---|
| **Atrocious V6** (daily driver, 4.14.186) | Samsung A31 4.14 | [`Mouhamad10/SM-A315F`](https://github.com/Mouhamad10/SM-A315F) (branch `A315FXXS5DXB1`) |
| **Lucreticus** (4.14.357 + eBPF backports) | stardustps mt6768 | [`Mouhamad10/kernel_samsung_mt6768-lucreticus`](https://github.com/Mouhamad10/kernel_samsung_mt6768-lucreticus) (branch `r1-Armaros`) |
| **A31 4.19 port** (this kit) | Xiaomi `fire` 4.19.325-cip @ `9937de9f6` | upstream [`mt6768-dev/android_kernel_xiaomi_fire`](https://github.com/mt6768-dev/android_kernel_xiaomi_fire) + apply [`patches/`](patches/) |
| **ROM** | One UI 8 port on stock A12 vendor | [`Mouhamad10/UN1CA`](https://github.com/Mouhamad10/UN1CA) (branch `sixteen`) |

## A31 Linux 6.6 track — experimental, pinned and non-flashable

The exact currently-running A315F Atrocious V6 public0 boot supplied by the
device owner is recorded as a **working legacy donor**, separately from the
stock boot contract. Its hashes, boot-v2 layout, embedded config inventory,
ramdisk identity, DT-table identity and audited charging values are pinned in
[`sources/a31-working-boot-atrocious-v6-public0.json`](sources/a31-working-boot-atrocious-v6-public0.json).
The binary itself is not committed. This evidence confirms legacy support for
RTL8187/RTL8822BU, S2MU106 charging/battery and the user's Android 16/17 ramdisk
contract; it does not make those drivers Linux 6.6-compatible by itself and it
does not prove AVB is globally disabled. Charging limits will not be copied
without preserving the original thermal, cable and PD/MUIC safety controls.

The 6.6 effort is separate from the GSI system-image engine and the historical
4.14/4.19 work. Its reproducible source lock is
[`sources/a31-6.6.lock.json`](sources/a31-6.6.lock.json), and the completed,
evidence-linked CI sequence is recorded in
[`docs/a31-6.6-ci-progress.md`](docs/a31-6.6-ci-progress.md).

### Verified host-build status

- Android 15 Linux 6.6 `gki_defconfig` builds a real ARM64 `Image`,
  `vmlinux`, `System.map`, BTF, `Module.symvers`, in-tree modules and the
  final `.config`.
- Native eBPF/BTF settings and a checked generic early-boot minimum are merged
  into that build. The verified minimum covers initramfs/devtmpfs, Android
  Binder/BinderFS, cgroups, seccomp, SELinux, modules, MMC block, pstore/ramoops,
  EXT4/F2FS/EROFS, dm-crypt/dm-verity and filesystem/inline encryption.
- The pinned MT6768 base DTB is compiled through Linux 6.6 Kbuild and composed
  offline with the A31 identity and S2MU106 overlays. The resolved tree retains
  the A31 model and S2MU106 addresses; the fuel-gauge node deliberately remains
  disabled until its runtime contract is complete.
- Staged S2MU106 MFD/IRQ, MUIC core/notifier/chip and A31 fuel-gauge sources
  compile and pass real `MODPOST`, alias, dependency/load-order and matching
  kernel-release checks against the same GKI build.
- Run [#100](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49027629723)
  completed the tenth meaningful cycle after #90. Its release-consistent
  integration bundle is artifact `16640606032`, digest
  `sha256:23382b720048453edb3f14bd9187a326b0914782391fa3087f38ac602de9811b`.
- Cumulative preflight [#134](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49702513166)
  passed 69 unit tests plus the complete Image, DT, S2MU106/MUIC/fuel-gauge,
  clock-probe and archive-manifest gates. Its externally downloaded integration
  artifact `16956214362` passed all 22 internal hashes (ZIP SHA256
  `3a3595b6cc44369c06d55842673459d0127e7f75ec2d3dc23318fe25ee029718`).
- Native MML now compiles and links as a 35-object AArch64 relocatable composite.
  This is deliberately recorded as **not** a full-Image display link and not a
  hardware/display result.
- The native five-object MediaTek system-heap Kbuild composite now compiles as
  ARM64 and supplies all 13 heap-provider symbols identified by the DRM audit.
  Replacing the isolated heap object reduced the measured transitive DRM gap
  from 24 symbols to 6. Module-entry and SMI diagnostic symbol collisions are
  still open, so this is not a full-Image display link or flashable output.
- Four additional pinned native provider objects close those last six measured
  imports. The post-provider audit now reports zero missing transitive symbols,
  zero pending ACK helpers and zero baseline export collisions across the 20
  objects. Native Kbuild topology still has to eliminate independent module
  entry points and duplicate SMI diagnostic helpers before a real integrated
  link can be claimed.

These are compilation, link, metadata and offline-DT results. They do **not**
prove A31 boot, storage access, display, charging, radio or any other hardware
operation, and the integration bundle is intentionally non-flashable.

### Sources, packaging boundary and next work

The source lock pins Android Common Kernel 6.6, the A31 stock source, MT6768
platform modules and Connac1 connectivity. The Samsung S2MU106 donor is pinned
separately and transformed by deterministic repository tools; its provenance
and exact revisions are recorded in the source manifests rather than branch
names. `tools/a31_66_sources.py` refuses moved source tips.

The checked boot contract records A31 header-v2 facts (2048-byte page, 32 MiB
partition, load offsets, board identifier and Samsung trailer) from a pinned
public recovery reference, but deliberately rejects that reference's permissive
command line and test AVB key. An exact SM-A315F stock boot image from firmware marker `A315FXXU5DXJ1` has now
been supplied and audited by SHA-256. It confirms header v2, 2048-byte pages, a
32 MiB partition, board `SRPSL24A005`, one Android DT-table entry, the production
ramdisk and an AVB 1.0 footer. The proprietary binary is not committed. The
repacker preserves the stock ramdisk/header contract and replaces only the
kernel and DT table, but emits an explicitly unsigned candidate without copying
the stale stock AVB footer. No physical boot or flash-safe release is claimed.

Remaining kernel work includes the device-specific MT6768 storage controller,
clock/regulator/power dependencies, complete A31 board DT, charger/USB-PD,
panel/touch and remaining vendor modules. Future A41 support must reuse only
proven common MT6768 layers and stays deferred until the A31 path is complete;
no A41 pipeline is built here.

To reproduce the locked checkout without overwriting anything:

```sh
python3 tools/a31_66_sources.py \
  --manifest sources/a31-6.6.lock.json \
  --destination ../a31-6.6-source-bundle \
  --out ../a31-6.6-sources.json
```

## Start here

1. [`docs/01-device-facts.md`](docs/01-device-facts.md) — SoC, partitions, boot image layout, encryption.
2. [`docs/06-gsi-porting.md`](docs/06-gsi-porting.md) — current GSI intake, extraction, compatibility, rebuild and known limitations.
3. [`bring-up/recovery-test-method.md`](bring-up/recovery-test-method.md) — **read this before flashing anything.**
   You test a new kernel by writing it to the **recovery** partition, which never touches `/data`.
4. [`bring-up/crash-database.md`](bring-up/crash-database.md) — every boot crash hit so far, its root cause, and the fix.

## License

Kernel patches are GPL-2.0 (they derive from the Linux kernel). Scripts and documentation in this
repo are provided as-is for the porting community.

## Boot-log triage

Feed a kernel log (text or a binary ramoops/pmsg dump) to
[`tools/triage-bootlog.py`](tools/triage-bootlog.py) — or the
**"Triage a boot log"** GitHub Action — and it matches the log against a database of known
signatures and tells you which fault fired and where its fix is documented. See
[`bring-up/boot-log-signatures.md`](bring-up/boot-log-signatures.md).

## Current GSI Port Engine contract (authoritative as of 2026-12-05)

This section describes the **current** `.github/workflows/gsi-port.yml` implementation. Older dated development-log entries below are historical snapshots; where they describe ZIP output, ext4 output, older compression support, or an earlier feature scope, this section and the current workflow file take precedence.

### Target and non-goals

- Primary target profile: **Samsung Galaxy A31 SM-A315F**, MediaTek **MT6768 / Helio P65**, stock vendor baseline **Android 12 / A315FXXS5DXB1**, documented kernel baseline **4.14.186**.
- The workflow is a **system-image-only** pipeline. Its final image artifact is exactly **`system.img` in EROFS**. It does not produce a flashable ZIP, boot/vendor/odm image, super image, or full firmware package.
- EXT4 and EROFS are supported **source** filesystems for extraction/editing. The final output is EROFS only.
- The workflow uses a verified **SM-A315G / A315GXXU5DXJ1 Lumi image as a comparison-only donor**, not as the SM-A315F target vendor. It mounts the original donor read-only, runs cross-partition audits, and may patch only a separate writable comparison copy for a narrowly guarded bridge mutation. That artifact is never an A315F flash image. Exact A315FXXS5DXB1 vendor/ODM inputs remain required for target certification or target vendor edits.
- Vendor/HAL/RIL/audio/camera/sensor/kernel incompatibilities that require target vendor, boot, DT, or kernel changes remain findings for a separate, explicitly authorized workflow.
- **SELinux release gate:** before a ported image can be repacked, the System/Vendor split CIL must compile against the A31 policy ceiling using the verified A315F vendor tree. A failed, incompatible, unverified, timed-out, or missing-vendor audit blocks image publication; an assumed policy version is still explicitly not a boot result.
- A successful GitHub build is not proof of a successful Android boot, working radio/camera/audio, correct SELinux runtime behavior, or device-kernel EROFS compatibility.

### The correct GitHub Action

Run **Actions → Port GSI for A31 (SM-A315F) → Run workflow**. The implementation is `.github/workflows/gsi-port.yml`.

Do not confuse it with **GSI Port Workbench**: the workbench is an intake/analysis tool and is not the image-edit/rebuild workflow.

The current manual inputs are:

| Input | Required/default | Meaning |
|---|---|---|
| `gsi_url` | Required | Direct URL to a system image/archive, OTA `payload.bin`, or raw/Android-sparse `super.img`. |
| `label` | `gsi` | Run/output label; 1–60 permitted characters. |
| `lcd_density` | `420` | Density value injected by the current system recipe; accepted range 100–1000. |
| `erofs_compression` | `lz4hc` | Output encoder: `lz4` or `lz4hc`. |
| `erofs_compression_level` | `12` | Integer 1–12; meaningful for LZ4HC. |
| `system_partition_limit_bytes` | Blank | Exact target logical-system capacity. Blank means capacity is **NOT_ASSESSED**, not that the image is guaranteed to fit. |
| `payload_slot` | `auto` | OTA slot selection: `auto`, `a`, or `b`. |
| `archive_member` | Blank | Exact safe relative member path when ZIP/7z/TAR contains ambiguous system-image candidates. |
| `super_metadata_slot` | `0` | LP metadata-copy index 0 or 1; this is not the Android A/B slot. |
| `super_partition` | `system` | Exact logical partition: `system`, `system_a`, or `system_b`. |
| `mirror` | `true` | Also attempt a GoFile mirror. GitHub artifact upload remains the primary result. |

For a direct Pixeldrain download URL, paste the **direct file/API URL**, not a preview page. The workflow downloads on the GitHub-hosted runner; it does not require the image to be uploaded into this repository or downloaded to the operator's computer. Direct downloads are bounded to 16 GiB. HTML/text responses, empty files, unsafe archive paths, ambiguous image selection, unsupported filesystems, and invalid input values are rejected or retained as intake diagnostics rather than being represented as successful ports.

### Processing stages

1. **Validate inputs** — validate URL presence, label, density, compression, level, LP slot/partition selection, archive member path, and optional capacity.
2. **Prepare runner** — free disk space and install filesystem/image utilities. The OTA payload dumper is pinned to release 2.1.0 and its archive SHA-256 is checked before installation.
3. **Download source** — download the direct URL, or resolve a GoFile share. The source is retained in the job workspace for diagnosis.
4. **Normalize the container safely**:
   - raw EXT4/EROFS image;
   - ZIP/7z/TAR image archive, with exact member selection when ambiguous;
   - XZ, gzip, LZ4, Zstandard and Android sparse wrappers where supported;
   - OTA payload extraction through pinned `payload-dumper-go`;
   - raw or sparse dynamic `super.img` extraction using AOSP LP tools in an isolated container, with an explicit metadata-copy index and exact system partition name.
5. **Gate unsupported layouts** — F2FS/unknown filesystems are diagnostic-only. If OTA/super contains a separate `system_ext` partition, the workflow deliberately stops before porting and records that a separate merge audit/review is required. The audit is read-only; it does not merge the trees.
6. **Prepare the source tree** — EXT4 is checked and mounted read/write. EROFS is mounted read-only, copied with metadata preservation, and compared against a source snapshot before edits.
7. **Apply the current A31 system pass** — the workflow invokes `gsi/compat_engine.py` for the selected SM-A315F profile and configured density. The workflow may add APK overlays supplied in `gsi/a31-overlays/`. The compatibility engine is a staged inventory/audit engine; do not interpret every stage as an automatic repair.
8. **Rebuild** — `tools/erofs_rebuild.py` creates the final EROFS `system.img` using the selected LZ4/LZ4HC mode and level.
9. **Capacity gate** — when an exact byte limit is supplied, compare the built image size against it. An over-limit image fails. If no limit is supplied, the build can continue but the result is not certified to fit the target logical partition.
10. **Post-build verification** — confirm EROFS format, read-only mount the result, verify the requested density exists, and compare the rebuilt tree against the pre-build manifest.
11. **Publish artifacts** — upload the image-only artifact `a31-system-image`; upload forensic reports as `a31-filesystem-verification`. If normalization cannot proceed, upload intake diagnostics as `a31-gsi-intake-diagnostics`. A GoFile mirror is attempted only when enabled.

### Output and verification semantics

| Result | Meaning |
|---|---|
| `a31-system-image` | Contains the final EROFS `system.img`; only created after the source is processable and rebuild/post-build checks pass. |
| `a31-filesystem-verification` | Intake status, compatibility report, EROFS rebuild report, source/output metadata manifests and relevant LP extraction report when available. |
| `a31-gsi-intake-diagnostics` | Source/normalization diagnostics when the input cannot safely enter the editable pipeline. |
| `partition_capacity_status=PASS` | Output byte size is within the exact capacity supplied by the operator. |
| `partition_capacity_status=NOT_ASSESSED` | No exact capacity was supplied. Do not call the output flash-fit. |
| `post_build_verification=PASS` | Host-side EROFS mount, density and recorded filesystem-tree metadata checks passed. This is not an A31 boot test. |

The metadata comparison records available file content hashes, file types, modes, numeric uid/gid, timestamps, symlink targets, hard-link relationships and readable xattrs. The host's ability to expose SELinux xattrs depends on its LSM/mount environment; an unavailable label view must remain explicitly incomplete, not be reported as a verified match.

### Port Engine: diagnosis is not the same as repair

There are two related but distinct components:

- `gsi/compat_engine.py`: the 20-stage A31 compatibility inventory/audit invoked by the main port workflow. It inventories evidence across system properties, init services, BPF/APEX, framework/HAL candidates, VINTF, ELF/linker and related compatibility domains. Many findings require human review and target-specific evidence.
- `tools/port_engine.py`: boot-log signature diagnosis plus guarded recipe proposal/application support. It matches known log signatures, correlates signatures, consults the historical patch-knowledge database, and can generate proposals only from explicit recipes whose file paths and SHA-256 preconditions match.

The Port Engine's supported automatic edit primitives are intentionally narrow: `set_property` and a unique exact-text replacement, both protected by file SHA-256 preconditions. A recipe must match a detected signature and target file; unsafe paths, missing files, duplicate targets, hash mismatches, or non-unique replacement text are rejected. Applying requires explicit `--apply`, a tree and a recipe file. The historical knowledge base is **advisory only**: knowledge matches never become patch operations automatically. Unknown signatures remain diagnostic-only.

Relevant local interfaces:

```sh
# Diagnose a text or binary ramoops/pmsg/last_kmsg capture:
python3 -I tools/triage-bootlog.py path/to/console-ramoops.txt

# The Port Engine emits a diagnosis/report and, where eligible, a guarded proposal:
python3 tools/port_engine.py path/to/boot.log --report port-engine-report.json --patch port-engine-proposal.json

# Read-only property-context audit / other subsystem audits:
# See each tool's --help and docs/06-gsi-porting.md before running.

# Compare system-side property_contexts with separately extracted A31 vendor/odm:
python3 gsi/property_contexts_audit.py system_tree \
  --compare-tree vendor_tree --compare-tree odm_tree \
  --output property-context-cross-tree.json
```

Do not treat a report, a suggested historical patch, or a generated proposal as applied. Review the report and proposal, verify every precondition, then use the explicit apply path only after the patch has a target-specific justification and a rollback plan.

The property-context audit is read-only. Its optional repeatable `--compare-tree` input can compare a GSI/system tree with separately extracted target vendor/odm trees; rules are tagged by source so cross-partition duplicate prefixes and differing contexts are traceable. It does not decide Android property-info precedence or repair rules. Prefix/exact overlaps remain review candidates until checked with the matching Android release parser.

### Two known One UI 9.5 boot blockers recorded in the signature database

These signatures were added as **fatal diagnostics**. They do not currently constitute automatic repairs:

1. **SELinux policy v29 / ioctl extended permissions** — `secilc`/libsepol reports that policy version 29 cannot encode ioctl extended-permission rules. This is a policy compilation/load failure, not an ordinary AVC denial. Permissive mode cannot make an invalid binary policy compile. Inspect the exact CIL inputs and requested output policy version; verify the target kernel's supported policy version before considering a version change. If the target cannot load a newer version, adapt only the incompatible rules after semantic analysis and validate the merged policy. Never blindly bump the version or globally delete `allowxperm`.
2. **Duplicate property-context prefix** — init reports a duplicate prefix for `init.svc.vendor.wvkprov_server_hal`, then fails to initialize the property area. Audit all applicable `property_contexts` sources (system, system_ext, product, vendor and odm), compare match type and SELinux context, and identify the correct partition owner. Reconcile only the proven duplicate and rerun the relevant serializer/boot validation. Do not disable the HAL merely because its service name appears in the error.

These are separate failures observed in separate boot captures. Do not merge their traces into one causal chain without evidence. The read-only property-context audit can identify duplicate prefix keys and conflicting contexts; the signatures explain the failure. Neither feature proves that the offending policy/context was modified or that the device now boots.

### Historical Claude patch knowledge and variant safety

`gsi/patch_knowledge.json` contains historical records distilled from:

- `RESUMEN_PROYECTO_A31.md`
- `ColorOS17_PYB110_Patches_Log.txt`
- `All_Systems_Patches_List.txt`

The records are a searchable evidence base, not a universal patch script. Their historical device label is **SM-A315G**, while this repository's active target profile is **SM-A315F**. Both are MT6768 variants, but that alone does not prove identical firmware, vendor blobs, partition capacity, ELF builds, offsets, HAL versions or SELinux policy. Every proposed reuse must be revalidated against the exact target artifacts.

Historical binary offsets are not safe to apply without the donor/target file SHA-256, ELF build ID, architecture, file size, expected instruction bytes and surrounding control flow. A filename match or a successful boot on another ROM/variant is not sufficient evidence. The database's own policy keeps historical matches at human-review status; it never silently auto-applies them.

### A31 EROFS support: what is known and what remains untested

The recorded SM-A315F kernel source evidence is branch `A315FXXS5DXB1`, commit `7094c6dc05cfe30576d0f01bf0109bcc1c369ed5`. Its `a31_defconfig` enables `CONFIG_EROFS_FS=y`, `CONFIG_EROFS_FS_ZIP=y` and `CONFIG_EROFS_FS_XATTR=y`; the inspected EROFS source includes the documented VLE and flat-compression inode layouts and uses the LZ4 decompressor.

LZ4HC is an image-builder/encoder choice; it produces LZ4 streams decoded by the kernel's LZ4 decompressor. This is **static source/config evidence only**. It does not prove that the exact installed kernel binary can mount the exact generated image. A host Ubuntu EROFS mount test is not an A31 device-kernel mount test. The profile explicitly records A31 runtime mount validation as not performed.

### Target facts that must be measured, not guessed

- **Exact model:** active profile SM-A315F; historical patch notes are SM-A315G. Revalidate across variants.
- **System partition capacity:** profile capacity is currently unset/unverified. Historical records contain conflicting candidate sizes (5,988,556,800 and 5,995,782,144 bytes). Obtain the exact value from the target firmware's LP metadata or device block mapping. Never infer capacity from the donor image's size.
- **Partition layout:** the documented A31 profile places `system_ext` content under `/system/system_ext`; a donor with a separate logical `system_ext` is gated for manual merge review. Do not assume it can be copied automatically.
- **Vendor compatibility:** system-only edits cannot repair a missing/incompatible vendor HAL, modem/RIL, camera, audio, sensor, DT or kernel interface.
- **Kernel/API compatibility:** no universal Android API ceiling is asserted. Compatibility is build- and subsystem-specific.

### Security and data-integrity rules

- Use direct, trusted source URLs; keep access tokens, passwords, private download cookies and other secrets out of commits, README examples, workflow inputs and logs.
- Never treat an arbitrary archive as safe to extract wholesale. Use bounded extraction and exact member selection; reject absolute paths, traversal components and unsafe symlinks.
- Keep donor inputs read-only where the workflow specifies; preserve the original source image and record hashes/provenance.
- Do not delete duplicate-looking files, HALs, services, properties or policy rules based only on names. Establish ownership, references, contexts and runtime dependency first.
- Do not change vendor, boot, odm, super metadata, fstab or partition layout from the system-only workflow.
- Keep patches reviewable, hash-locked, transactional where supported, and reversible. If a precondition fails, stop instead of forcing the edit.
- A capacity-unverified output is not flash-ready. Back up device data and retain a known-good recovery path before any physical test; use the repository's recovery-safe test method.

### Validation status and known gaps

The recorded CI run #800 passed 223 repository unit tests plus workflow lint and the listed synthetic/host-side extraction, EROFS and analyzer checks. Dedicated VINTF, evidence-pipeline and ELF-audit runs were also recorded as passing. Those results validate code paths and fixtures exercised by CI; they do not establish an end-to-end One UI 9.5 port or a physical SM-A315F boot.

Still not established by the current repository evidence:

- A full end-to-end run on the user's original One UI 9.5 RAW EXT4 image.
- A verified repair for either of the two fatal One UI 9.5 SELinux/property-context failures.
- Runtime mount of the generated EROFS image by the exact A31 kernel binary.
- Exact target partition-capacity verification for the intended firmware.
- Physical boot and hardware validation on SM-A315F.
- Automatic application of binary/DEX, SELinux, VINTF, HAL/ELF, BPF/APEX or separate-system_ext repairs.

Keep PR #12 in Draft until the missing target-specific and physical-device evidence exists. CI green means the tested software checks passed; it is not a boot-success badge.

### Current implementation references

- Main image workflow: [`.github/workflows/gsi-port.yml`](.github/workflows/gsi-port.yml)
- Workbench/analysis workflow: [`.github/workflows/gsi-workbench.yml`](.github/workflows/gsi-workbench.yml)
- Compatibility engine: [`gsi/compat_engine.py`](gsi/compat_engine.py)
- Target profiles: [`gsi/target_profiles.json`](gsi/target_profiles.json)
- Historical patch knowledge: [`gsi/patch_knowledge.json`](gsi/patch_knowledge.json)
- Boot signatures: [`tools/boot-signatures.json`](tools/boot-signatures.json)
- Guarded boot-log Port Engine: [`tools/port_engine.py`](tools/port_engine.py)
- Property-context audit: [`tools/property_context_audit.py`](tools/property_context_audit.py)
- EROFS rebuild: [`tools/erofs_rebuild.py`](tools/erofs_rebuild.py)
- Tree metadata manifest: [`tools/tree_metadata.py`](tools/tree_metadata.py)
- Detailed GSI operating guide: [`docs/06-gsi-porting.md`](docs/06-gsi-porting.md)
- Getting started: [`docs/GETTING-STARTED.md`](docs/GETTING-STARTED.md)

## Activity log

### 2026-12-05 — EROFS-only output, fatal boot signatures and bounded evidence consistency

1. Restricted the main GSI workflow to produce exactly `system.img` as EROFS. The previous ext4 output path and output-format selector were removed; ext4 remains a supported *source* filesystem for extraction and editing. LZ4/LZ4HC selection and levels 1–12 remain available.
2. Extended the read-only property-context audit to report duplicate prefix keys separately from duplicate exact keys, including conflicting prefix contexts across partition files. Added regression coverage for the duplicate `init.svc.vendor.wvkprov_server_hal` case.
3. Added two independent fatal boot signatures: SELinux policy v29 rejecting ioctl extended-permission rules, and the duplicate wvkprov property-context prefix that prevents property-area initialization. Added focused signature-database tests.
4. Fixed a bounded-event accounting defect in `tools/boot_evidence.py`: when `--max-events` truncated the event list, the cluster summary previously still described the untruncated set. The extractor now stops storing after the configured cap, marks truncation only when an additional match exists, and builds clusters from exactly the retained events. Added tests for truncation, exact-cap behavior, PID normalization and invalid limits.
5. Hardened `tools/check_sepolicy_mapping.py`: failed `debugfs`/`fsck.erofs` inspection, corrupt images, unavailable tools and invalid mapping paths now return an inspection error instead of falsely reporting a missing SELinux mapping. Added ext4/EROFS and directory-path regression tests.
6. Corrected `tools/vintf_compare.py` to parse standard VINTF child elements (`name`, `version`, `transport`, `instance`) as well as legacy attributes and FQNames. Malformed/unreadable XML is now reported in `parse_errors` and marks the comparison incomplete rather than silently disappearing from the inventory. Added standard-manifest, FQName and incomplete-inventory tests.
7. No policy rule, HAL, vendor image, or device partition is automatically modified by these diagnostics.

**Verified CI at the latest code-tested commit `c0144107d61cf6677619018f89e89749c0f3e2ff`:** [A31 GSI Port Engine validation run #800](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47281068911) — PASS, all 223 repository unit tests, actionlint, pinned payload-dumper-go verification, system_ext audit, real 7z exact-member extraction, synthetic AOSP sparse-super extraction for both metadata slots, EROFS LZ4/LZ4HC build/extract, filesystem inspection and analyzer smoke tests. [Static VINTF comparison tests run #3](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47280973895) — PASS. [Port Evidence Pipeline tests run #23](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47280973805) — PASS. [ELF audit comparison run #803](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47281068861) — PASS. No physical SM-A315F boot test is claimed.

Dated entries for runs done *on the repo owner's behalf, using their vendor/GSI and their
authorization* - not every commit, just end-to-end tool runs worth a record of what was tested
and what the result actually was.

### 2026-12-03 — Generic GSI intake hardening: dynamic super, archive selection, Zstandard and system_ext audit

Expanded the GSI path without changing the A31 vendor or pretending an audit is a merge:

1. Added raw/sparse `super.img` geometry detection and bounded LP extraction. The workflow now accepts only an explicitly selected `system`, `system_a` or `system_b` partition, keeps LP metadata-copy selection separate, and runs AOSP LP tools in an isolated container with read-only input/tool mounts and a dedicated output mount. Multi-backing-device layouts remain rejected.
2. Added real ZIP/TAR/7z archive inventory, exact archive-member selection for ambiguous system images, and bounded streaming Zstandard decompression. The selector rejects unsafe paths and refuses to route vendor/boot images as the system image.
3. Added a read-only `system_ext` merge audit. It reports collisions, metadata/xattr differences, symlink and hardlink hazards, external hardlinks as blocking conflicts, file-context inventory and VINTF duplicate HALs. It never applies a merge. If the host has no mounted SELinux LSM, it explicitly marks `security.selinux` visibility incomplete.
4. Changed standalone ext4/EROFS tree extraction to read-only mounts; ext4 uses `noload` to prevent journal replay, followed by `cp -a` and root-directory metadata restoration.

**Verified CI:** [A31 GSI Port Engine validation run #774](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47174532317) — PASS: 206 total unit tests (including the system_ext and super suites); the 14 system_ext audit tests and 26 super-extraction tests are also rerun in dedicated CI steps; actionlint, pinned payload-dumper-go SHA, real 7z inventory/exact-member extraction, AOSP `lpmake` sparse-super creation and `lpdump`/`lpunpack` extraction of both A/B system slots with byte-for-byte comparisons, and real EROFS LZ4/LZ4HC build/scan/host-mount round-trips. [ELF audit comparison run #777](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47174532399) — PASS. [ELF symbol comparison run #3](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47174461713) — PASS. [Port Evidence Pipeline run #21](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47174461767) — PASS.

**Limits:** the LP integration uses a synthetic sparse super image with real AOSP host tools; it is not yet a Samsung donor firmware test. EROFS mounts are host-kernel tests, not A31-device-kernel tests. The system_ext audit is planning-only, no automatic merge/repair is claimed, and no physical SM-A315F boot test has been performed. PR #12 remains Draft.

### 2026-11-25 — Android 16 GSI vs the lumi vendor: cause #1 checked, a full port run end-to-end

Two things, both against the official Google AOSP ARM64 GSI
(`aosp_arm64-exp-BP2A.250605.031.A3-13578795-82277143.zip`, Android 16 QPR1, no GMS) and the same
`vendor_a31_lumi.img` from [`oneos-a31` release `vendor-lumi-ext4-v1`](https://github.com/Mouhamad10/oneos-a31/releases/tag/vendor-lumi-ext4-v1)
used throughout [`crash-database.md#5`](bring-up/crash-database.md):

1. **Fixed `patch-vendor.yml` first** - its GSI-mapping-check step couldn't handle a `.zip` GSI
   (Google ships GSIs that way; the step only handled `.xz`/`.gz`/raw) and swallowed the mapping
   check's own exit code with `set +e`, so a missing-mapping failure would have silently shown as
   "success". Added zip extraction and `set -o pipefail`, so the step's own conclusion now *is*
   the mapping verdict.
2. **Ran `patch-vendor.yml`** with that GSI as `gsi_url`:
   [run 45768318966](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/45768318966) -
   every step succeeded, **including** "Download GSI and check sepolicy mapping", which means
   `tools/check_sepolicy_mapping.py` exited 0: **this GSI's `/etc/selinux/mapping/` still ships
   `31.0.cil`**, matching the vendor's `plat_sepolicy_vers.txt=31.0`. Cause #1 (sepolicy
   mapping-version gap) is **ruled out** for this specific vendor+GSI pairing - confirmed by the
   step's own conclusion, not by reading its log (log/artifact content isn't reachable from every
   environment that might run this check; the step conclusion is).
3. **Ran `gsi-port.yml`** on the same GSI as an actual port, not just the mapping check:
   [run 45768321305](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/45768321305) -
   every step succeeded end-to-end (download, normalize to raw ext4, apply the A31 system recipe,
   shrink/repack, assemble the flashing kit), producing the `a31-ported-gsi` artifact (~986 MB).

**What this does and does not prove:** the pipeline runs clean and cause #1 is cleared for this
GSI - that's real signal, worth having before spending a flash cycle on it. It is **not** a
confirmed boot on real hardware; nobody has flashed this exact output yet. If it still doesn't
boot, the mapping gap (cause #1) and the stale `product` fstab entry (cause #2, already fixed by
`tools/patch_vendor_fstab.sh` / the TWRP zip in [`flashable/`](flashable/)) are both now ruled
out or fixed, so the next failure would be a genuinely new fault - worth a fresh
`console-ramoops` capture and a `tools/triage-bootlog.py` run rather than re-suspecting either of
these two.

## Getting started

New here? Start with [docs/GETTING-STARTED.md](docs/GETTING-STARTED.md) for repository orientation, then use the current workflow contract above and [docs/06-gsi-porting.md](docs/06-gsi-porting.md) for GSI-specific operation. The README's current workflow contract takes precedence over older instructions in dated historical notes.


## GSI Port Engine development log

### 2026-11-27 — permissive GSI intake foundation (MT6768 / Helio P65 / Galaxy A31 SM-A315F)

- Reworked the GSI Action to accept direct image and archive URLs and preserve the payload if normalization or filesystem recognition is not possible.
- Added an intake/normalization helper for ZIP, 7z (when available), XZ, gzip, LZ4, Zstandard, and Android sparse images.
- ZIP/7z/TAR member selection requires a recognizable system-image name or an explicit exact `--member` path; multiple plausible candidates and missing/duplicate member paths fail closed.
- Outputs include source and normalized SHA256, split image chunks, and a status file.
- No porting success or boot compatibility is asserted: device-specific modifications are a work-in-progress and require verified tests.

**Next ideas:** build a filesystem-aware editing stage (ext4/EROFS), collect and index A31/A41 crash logs and console/pmsg/ramoops traces, add reproducible fixes with test cases, compare approaches from established GSI port workflows (including Cantium references once the exact source is identified), implement density/overlay/property and compatibility changes with audit logs, then run CI validation and device testing.

**Current scope:** intake and packaging foundation only. It does not yet perform a proven A31-specific ROM port or guarantee boot.


### 2026-11-27 — QuantumROM workflow study

- Reviewed the upstream QuantumROM workflow and `scripts/QuantumRom.sh`.
- Documented transferable engineering primitives (staged pipeline, profile-driven processing, filesystem detection/extraction/build, reproducible logs) and Samsung-specific steps that must not be copied blindly into a GSI workflow.
- Added [`docs/quantumrom-method-review.md`](docs/quantumrom-method-review.md) with verified findings and a proposed diagnostic-first port-engine architecture.
- QuantumROM is a Samsung firmware/custom-ROM builder; the inspected source does not establish arbitrary GSI porting or boot validation, so the kit will adapt reusable filesystem/pipeline techniques rather than claim equivalence.


### 2026-11-27 — read-only filesystem inspector

- Added `tools/gsi_fs_inspect.py`, a conservative metadata inspection stage: ext4 via `debugfs`, EROFS via `dump.erofs`, and F2FS via `dump.f2fs` when available. It does not mount images or modify them.
- Added CI dependencies for filesystem inspection tooling and tests covering unknown inputs and F2FS signature identification. Tool output is recorded as diagnostics, never treated as compatibility proof.
- Corrected `gsi_prepare.py` filesystem-signature handling after spotting a syntax defect in an intermediate F2FS change; the helper was rewritten cleanly and now identifies EXT4, EROFS and F2FS signatures.

### 2026-11-27 — payload extraction and normalization engine

- Added `tools/gsi_extract.py`: selects a single system payload from ZIP/TAR/7z archives without expanding archive paths, and normalizes XZ/gzip/LZ4/Zstandard and Android sparse payloads where the required tools exist.
- Produces `system.img` plus a JSON provenance report containing source/output SHA-256, selected archive member, transformations and filesystem hint. Raw unknown inputs are preserved rather than falsely classified.
- Added synthetic tests for safe ZIP-member handling and preservation of opaque payloads. Added F2FS recognition to the intake filesystem hint.
- The engine extracts/normalizes the image payload only; it does not yet unpack filesystem contents, modify ROM files, assess compatibility, or claim boot success. Tests and CI status remain pending actual workflow execution.

### 2026-11-27 — first diagnostic analyzer stage

- Added `tools/gsi_analyze.py`: read-only signature identification for Android sparse, ext4, EROFS, F2FS, XZ, gzip, LZ4, Zstandard, ZIP and TAR, archive listing where supported, SHA-256, candidate system image listing, and a JSON report explicitly marking compatibility and boot validation as unassessed.
- Added signature tests and a dedicated CI workflow for tests plus CLI smoke testing.
- Smoke-checked the four filesystem/image signatures (sparse, ext4, EROFS, F2FS) against synthetic byte fixtures in this session. This does **not** yet prove the GitHub workflow executed or test real images.
- Fixed TAR signature detection to inspect the TAR magic offset rather than the initial header bytes.
- Next: implement actual extraction backends, sparse conversion and safe archive-member handling, then image-level diagnostics and an audited recipe.


### 2026-11-27 — GSI port engine steps 3–7 foundation

- Added ZIP/TAR image-member inventory (no extraction) to make multi-image archive selection explicit.
- Added a heuristic scan for fstab, mount and logical-partition references in extracted trees.
- Added an A31 compatibility evidence report template and a CLI report that deliberately lists unresolved vendor/HAL, kernel ABI and SELinux checks rather than declaring compatibility.
- Added a documented reversible-recipe format; recipes are review/dry-run-first and not automatically applied.
- Added opt-in EROFS rebuild CLI restricted to standard LZ4 compression (`-zlz4`) or uncompressed output. LZ4HC and advanced EROFS features are excluded. Output hash/size and available fsck result are recorded; no boot claim.
- **Validation caveat:** these are newly committed foundations; runtime tests and actual device boot are not yet verified.


### 2026-11-27 — focused regression coverage and safety hardening

- Added tests for archive inventory, layout-reference scanning, compatibility-report honesty, and rebuild-tool absence handling.
- Fixed module-relative import handling in the A31 compatibility report.
- EROFS rebuild now refuses an output path inside the source tree and fails if an available fsck.erofs reports validation failure. Compression choices remain strictly standard LZ4 or uncompressed.
- Test execution/CI results remain pending confirmation from Actions.


### 2026-11-27 — bounded extraction and staged EROFS rebuild hardening

- Added streaming output bounds for external LZ4 and sparse-image converters; sparse headers are checked against the declared expanded size limit before conversion.
- Normalized payloads are staged in a unique temporary workspace, and final image/report files are replaced only after image processing completes. Inputs inside the output directory are rejected.
- EROFS builds now stage the output, validate compression and tree/output paths, run `fsck.erofs` when available, and preserve an existing output if validation fails.
- Added regression coverage for path rejection, sparse-size checks, duplicate ZIP members, and staged EROFS validation. These tests are committed but have not yet been executed locally or confirmed in Actions.


### 2026-11-27 — GSI workflow now uses bounded extractor

- Routed the manual GSI port workflow through `gsi_extract.py` rather than the older permissive intake normalizer; its provenance report is included with the packaged output.
- The current bounded extractor handles raw payloads, ZIP/TAR/7z-selected payloads, gzip/XZ, LZ4, Zstandard and sparse conversion when tools are present. 7z member extraction is streamed through a size bound rather than expanding archive paths into the workspace.
- GitHub Actions should execute the test suite on this push; execution results are not yet verified from this session.


### 2026-11-27 — configurable expanded-image limit

- The extraction ceiling is configurable instead of fixed: the CLI accepts `--max-bytes`; the manual GSI workflow exposes `max_bytes` with an 8 GiB default (8589934592 bytes). Users can raise it for large payloads or lower it to constrain extraction. This ceiling applies to the expanded normalized payload, not the compressed download size.
- Added regression coverage for choosing a ceiling that permits a larger payload and rejects a payload beyond the chosen ceiling. Test execution remains unverified.


## System compatibility audit (experimental)

A new read-only tree analyzer (`tools/system_tree_audit.py`) inventories ELF dependencies/SONAME duplicates, property value conflicts, init scripts, APK/APEX and overlay paths. It deliberately does not delete duplicate libraries or change properties/HAL services automatically: duplicate names are not evidence of boot-breaking conflict. See [docs/system-tree-audit.md](docs/system-tree-audit.md). **Actual Flyme OS 16 image testing is pending** because the Pixeldrain payload could not be downloaded in this session. This analyzer is not yet an automated image extractor or a verified porting patch engine.


### 2026-11-28 — expanded system-side evidence inventory and guarded reversible patches

- Expanded the read-only analyzer to capture init service declarations, linker-config files, fstab candidates and filename-based HAL/service leads alongside ELF dependency hashes, SONAME findings, property conflicts, APK/APEX and overlays.
- Added a reversible extracted-tree property patch helper with SHA-256 preconditions, rollback manifests and guarded rollback; it refuses a stale source hash or changed patched file.
- Added synthetic tests and CI for patch apply/rollback and hash rejection. Real-image testing remains pending; this is not a boot-compatibility verdict.
- Layout rule: `super` is a dynamic-partition container; logical `system`, `vendor`, `odm`, `product` are distinct, and this kit does not assume a standalone `system_ext` image. The system-side analyzer scans the supplied tree including system_ext files when merged there.


### 2026-11-28 — read-only image extraction stage

- Added `tools/system_image_extract.py` to extract supported raw ext4/EROFS system images without mounting or writing to the image; it refuses unknown formats and non-empty destinations.
- Added extraction guard tests and CI. Sparse/compressed input still requires normalization first; extraction fidelity must be verified and is not boot validation.


#### Validation snapshot (2026-11-28)

- Reversible property patch CI run `46121784821`: **success** (apply/rollback and hash-precondition tests).
- System tree audit CI run `46121827554`: **success** (synthetic property-conflict, init-service, linker-config and inventory smoke test).
- System-image extraction guard CI `46121859555`: **pending at this update**; not yet counted as passing.
- Port-engine validation `46121827560`: **success** for commit `b7f20190` (existing engine validation; does not validate real ROM compatibility or image extraction).


### 2026-11-28 — patch-engine preflight hardening

- Property patch application now validates every operation and source hash before writing any target file; duplicate target-file operations are refused.
- Writes use staged temporary files and replace, and failures during the write sequence trigger restoration of already-written targets.
- Duplicate active assignments for the same property are collapsed into a single assignment while comment lines remain untouched; added regression tests for preflight refusal and duplicate keys.
- These are extracted-tree operations only. Property semantics and device compatibility still require evidence and runtime validation.


### 2026-11-28 — init graph evidence expanded

- Analyzer now captures init `import` declarations and `on` trigger blocks in addition to service declarations. These are textual leads to dependency/activation paths, not runtime state.
- Regression fixture verifies import and trigger extraction.


### 2026-11-28 — ELF ABI/linker metadata inventory

- The system-tree audit now records ELF class, machine architecture, endianness, requested interpreter and RPATH/RUNPATH in addition to SONAME, DT_NEEDED and SHA-256.
- Added a compiler-generated shared-library regression test for those fields. CI verification is pending for this commit; this metadata is evidence for donor/target comparison, not proof of Android namespace resolution or boot compatibility.


### 2026-11-28 — donor/target ELF audit comparison utility

- Added `tools/compare_system_audits.py` to compare analyzer JSON inventories: SONAME names missing from the donor, DT_NEEDED names missing from each inventory, and ABI metadata differences for shared SONAMEs.
- Added regression tests and a dedicated Actions workflow. The report explicitly does not assess Android linker namespaces, symbol compatibility or boot/runtime compatibility. No libraries are copied or modified by the comparison.


### 2026-11-28 — analyzer integrity correction

- During a targeted source inspection after expanding ELF ABI collection, malformed generated Python text was detected in the analyzer. Replaced the affected analyzer body with a clean implementation and retained the ABI fields, read-only behavior, inventory and CLI outputs.
- This was caught by source inspection before counting the expanded analyzer as validated. Awaiting fresh CI for the repair and the comparison utility.


### 2026-11-28 — audit regression coverage expansion

- Added analyzer regression cases for init import/trigger/service extraction and graceful recording of malformed ELF candidates.
- Added comparison regression coverage for duplicate SONAME candidates, preserving multiple paths instead of flattening them.
- These additions are source-level commits; their CI outcomes are still pending confirmation.


### 2026-11-28 — malformed ELF handling

- Hardened the analyzer's `readelf` wrapper to treat nonzero tool exit status as a parse failure. Malformed/truncated ELF candidates are recorded under audit errors rather than silently producing incomplete ABI metadata. Regression test added earlier for this path; CI confirmation pending.


### 2026-11-28 — reversible patch path-boundary regression test

- Added a test ensuring the property patch helper rejects a symlink whose resolved target lies outside the extracted-tree root, before writing. The outside target is asserted unchanged. CI is pending.


### 2026-11-28 — evidence-driven system Port Engine (experimental)

- Added `tools/port_engine.py`: reads the existing boot-signature database, reports matching diagnoses and same-log correlations in JSON, and emits guarded property-patch proposals from explicit maintainer recipes only.
- Auto-apply is limited to recipe-backed property changes with exact SHA preconditions, path containment, and the existing rollback-capable transactional patcher. No recipe/no match means no modification.
- Added tests for diagnosis/correlation, proposal vs apply + rollback, and stale recipe rejection; CI is currently running.
- Scope caveat: this is not yet an autonomous source-level kernel/ELF/APEX/SELinux/init repair agent; it does not infer unknown stack-trace fixes or claim boot success.


### 2026-11-28 — Port Engine guard hardening

- Recipe parsing now rejects incomplete recipe records, path escapes, stale hashes, and duplicate target files before emitting/applying changes.
- Added regression tests for recipe path symlink escape and duplicate target file ambiguity.
- Prior engine commit CI completed successfully on the diagnosis, proposal/apply/rollback and stale-hash tests. The latest hardening/test commit CI is pending final confirmation.


### 2026-11-28 — Ordered boot evidence extraction

- Added `tools/boot_evidence.py`: read-only line-oriented extraction of kernel fault, tombstone/signal, reboot, linker, SELinux denial, init service and APEX error events.
- Outputs ordered event excerpts and repeated-event clusters with explicit limitations; input-line ordering is not causal proof, and teardown collateral may appear.
- Added regression tests and CI. This is evidence extraction only—no patch generation or device modification.


### 2026-11-28 — Multi-source port-log analysis v2

- Added `tools/port_log_analyzer.py` for mixed console/kernel, ramoops/console-ramoops, pmsg/p-message, logcat and dmesg-style text (heuristic source recognition).
- Categorizes SELinux denials, linker/ABI failures, repeated-library conflict indicators, service crashes, APEX/init, reboot, mount/AVB, VINTF, property, zygote/framework and storage events.
- Produces grouped fingerprints, occurrence counts, prioritized review guidance and Markdown/JSON reports.
- Patch planning is deliberately review-only: no blanket SELinux relaxation, arbitrary service disabling, library copying, or log-driven filesystem edits. Any concrete patch must be tree-informed, hash/path guarded and reversible.
- Added tests and dedicated CI workflow.


## Unified evidence pipeline

The read-only `tools/port_pipeline.py` orchestrates log analysis, inventory correlation, optional donor/target compatibility evidence, and a ranked event review list.

```bash
python3 tools/port_pipeline.py boot.log target-audit.json --donor-audit donor-audit.json --json report.json --markdown report.md
```

The donor audit is optional. Rankings are heuristic and do not establish causality. The pipeline does not generate or apply patches, alter ROM trees, or certify boot compatibility.


## Subsystem intelligence (static, read-only)

The unified evidence pipeline includes structured subsystem hints and can scan an extracted tree for VINTF XML and Android linker configuration inventory. This is inventory and triage only; it does not evaluate runtime compatibility.

```bash
python3 tools/port_pipeline.py boot.log target-audit.json --donor-audit donor-audit.json --tree extracted-target --json report.json --markdown report.md
```

`--tree` is optional. Output remains review-only; no patch is generated or applied. See `tools/subsystem_intelligence.py` and its tests.


## 2026-11-28 — Stages 10–12 hardening and CI

- **Stage 10:** Hardened guarded property recipes against symlink targets and duplicate resolved targets; added backup collision preflight and backup-directory boundary checks; preserved file mode; attempted rollback on write failure. Added regression tests.
- **Stage 11:** Read-only HAL/VINTF/vendor evidence scanner and regression coverage for manifest XML, init RC, linker configuration, SELinux policy and ELF inventory. Evidence is static and does not prove runtime integration.
- **Stage 12:** Expanded filesystem validation for symlink escapes, dangling links, duplicate properties, hashes, and malformed init-line indicators. Result levels remain filesystem-only and do not represent boot validation.
- **CI:** The Compatibility Engine tests and A31 Port Engine validation workflow passed on the tested commits; ELF audit comparison tests also passed. Confirmed workflow jobs succeeded.
- **Limitations:** No real-GSI execution, Android boot test, ABI/linker namespace validation, HAL runtime test, or SELinux policy compilation is claimed.


### 2026-12-03 — system-image scope correction and EROFS compression choices

- Corrected compatibility Stage 16: when the input is a standalone system.img tree (root-level build.prop and no child system/ partition directory), it now reports the sibling-partition layout as **not assessable** instead of falsely reporting vendor, product, odm and system_ext as missing. Full multi-partition trees still receive the partition inventory.
- Added a regression test for this system-image-only case. The existing workflow continues to expose both EROFS compression modes: lz4 and lz4hc, with lz4hc as the default; the selected mode is validated and the rebuilt image is checked with `fsck.erofs --extract`, which scans the filesystem data and compressed extents.
- Validation boundary: the latest previously observed CI runs for the branch compatibility-engine and ELF-audit workflows were successful, but the new Stage 16 regression test must pass in a fresh run. No One UI 9.5 image has been obtained from the failed download attempt, and no new image build or A31 boot test is claimed.


### 2026-12-03 — GSI intake, OTA payload and metadata safety hardening

- Replaced wholesale archive extraction in the main GSI workflow with bounded member extraction. ZIP/7z/TAR system-image containers, compression wrappers and Android sparse images use the shared extraction helper; ambiguous/unsupported inputs are retained as diagnostic intake rather than reported as successful ports.
- Added a pinned payload-dumper-go 2.1.0 adapter with SHA-256 verification. Raw payload.bin and OTA ZIP payloads can list partitions and extract system/system_a/system_b; the workflow supports explicit A/B slot selection. If a separate system_ext image is present, it is extracted for diagnostics but the port is gated until its merge and A31 file-context/VINTF mapping are validated.
- Added tree metadata snapshots and comparison for file content, file type, mode, uid/gid, mtime, symlinks, hard-link groups and readable xattrs (including SELinux labels and file capabilities). The main workflow compares EROFS source-to-copy and rebuilt output-to-source trees.
- Hardened the guarded patch writer to preserve mode, ownership, xattrs and timestamps, and to refuse hard-link-breaking writes. Fixed large-image filesystem detection so it reads only magic offsets, not the whole image.
- Added an explicit SM-A315F target profile. The profile does not invent a partition capacity; the workflow accepts an exact system logical-partition limit and rejects oversized output when supplied. If omitted, the report marks capacity NOT_ASSESSED.
- Added a 59-entry historical patch knowledge base from the three supplied Claude records. It is advisory only; binary offsets require exact file SHA-256/build-id and all entries remain non-auto-applying. The database records the SM-A315G historical-source versus SM-A315F repository-target mismatch, conflicting system partition limits, and conflicting Android API-ceiling claims.
- EROFS rebuild supports LZ4 and LZ4HC with configurable level 1–12 (default 12). Compatibility Stage 16 now reads the selected A31 target profile and models system_ext as merged beneath system.
- Regression coverage includes payload/member extraction, metadata fidelity, target profiles, knowledge-base invariants, symlink and hard-link safety, compression selection, raw/sparse dynamic-super geometry, real AOSP LP metadata/partition extraction, system_ext merge auditing, and 7z archive inventory/extraction.
- **Not claimed:** no payload containing separate system_ext has been fully merged; super.img extraction has a guarded single-backing-device adapter and a real AOSP-tool round-trip against a generated sparse LP image in CI, but has not yet been exercised against a real Samsung super.img; no new GSI image has been built and booted on a physical SM-A315F. A successful static build is not a boot or hardware-compatibility result.


## Dynamic super image extraction adapter (2026-12-03)

- Added `tools/super_image_extract.py` for read-only LP metadata inspection and logical partition extraction using matching AOSP `lpdump`, `lpunpack` and (for sparse inputs) `simg2img` tools.
- The intake workbench distinguishes ordinary Android-sparse filesystem images from sparse dynamic-super images using LP geometry magic at primary/backup offsets; this is only a format prefilter, with full LP metadata validation still performed by the extractor.
- It accepts raw or Android-sparse `super.img`, selects the LP metadata slot explicitly, supports repeated exact-name partition selection or all partitions, applies byte and free-space limits, rejects unsafe metadata and multi-backing-device layouts, stages outputs privately, verifies output names/sizes and source immutability, and emits SHA-256 provenance.
- Unit tests use controlled fake host-tool executables and canonical `lpdump --json` field names; CI additionally creates a sparse LP image with AOSP `lpmake`, then extracts both metadata slots with real AOSP `lpdump`/`lpunpack`/`simg2img`. Real A31 `super.img` extraction remains unverified, and multi-device LP support is explicitly rejected; it does not merge `system_ext`, repack or flash.
- AOSP CLI contracts were checked against upstream `lpdump.cc` and `lpunpack.cc`; the adapter intentionally refuses to substitute third-party host tools.

## system_ext merge audit (read-only)

- `tools/system_ext_merge_audit.py` audits a separately extracted donor `system_ext` tree against the target system tree using the A31 profile's explicit `system_ext/` destination prefix.
- It reports path/content/type conflicts, mode/ownership/timestamp/xattr differences, internal and external hardlinks, symlink relocation, file_contexts candidates, VINTF XML syntax and duplicate HAL instances across versions.
- It recognizes the AOSP compatibility symlink `/system/system_ext -> /system_ext` as a manual-replacement review item; it never follows that link or changes either tree.
- The audit is strictly read-only. SELinux relabeling, VINTF reconciliation, ELF/linker/init validation and physical A31 boot testing remain mandatory before any merge/apply stage.


### Framework / DEX / ART audit (Stage 4 companion)

The main GSI workflow now emits `framework-dex-audit.json` alongside the 20-stage compatibility report. The read-only audit validates DEX magic/version, header, size, checksum and signature; inventories framework JARs and ART ODEX/VDEX/OAT/ART candidates; scans bounded text configs for framework JAR references; and records malformed archive/DEX evidence. It does not patch binaries or prove ART/runtime compatibility. See [docs/framework-dex-audit.md](docs/framework-dex-audit.md).


### HAL / ELF / Android Linker audit (Stage 5)

The GSI workflow publishes `hal-elf-linker-audit.json`: ELF `DT_NEEDED` dependency edges, candidate providers (including internal symlink aliases), ABI evidence, linker namespace configuration, VINTF HAL declarations and init service executable references. It downloads and SHA-256 verifies the published SM-A315G Lumi vendor comparison donor, mounts it read-only with `ro,noload`, and performs comparative cross-partition dependency analysis. This donor is explicitly marked `comparison-only`; it is not the target SM-A315F/A315FXXS5DXB1 vendor. If verification/mount fails, the report falls back to system-only/unassessed. See [docs/hal-elf-linker-audit.md](docs/hal-elf-linker-audit.md).


### Patch preflight / post-apply verification / rollback (Stage 6)

`tools/system_patch.py` now has an explicit `verify` command. It preflights every SHA-locked operation before writing, verifies each post-image SHA-256 immediately after apply, automatically restores and verifies pre-images on apply failure, and hash-guards plus verifies rollback. The dedicated transaction regression tests cover tampering and rollback refusal. See [docs/patch-transaction-safety.md](docs/patch-transaction-safety.md).


### EROFS LZ4 / LZ4HC rebuild and post-build verification (Stage 7)

Both compression modes remain supported; the GSI workflow defaults to LZ4HC level 12. The regression pipeline builds and mounts both modes, checks file/symlink round-trips, validates `fsck.erofs`, and exercises AOSP dynamic-super extraction for both slots. The image workflow verifies the rebuilt EROFS by read-only mount plus full source/output metadata comparison. A prior real One UI 9.5 build is recorded with image SHA-256 and 8,147-entry metadata PASS in [docs/erofs-rebuild-verification.md](docs/erofs-rebuild-verification.md). Boot is not inferred from build success.


## A31 boot-compatibility repairs
- The ELF dependency map now mounts each flat APEX payload read-only and includes its internal ELF providers; this prevents APEX-resident runtime/ICU/stats/tethering libraries from being misreported as absent.
- A split SELinux CIL compile gate is wired against the A31 policy ceiling (31); it reports exact-FCM or explicitly assumed-version results and never edits CIL automatically.


**Vendor provenance:** the Lumi image mounted by the workflow is an SM-A315G (A315GXXU5DXJ1) comparison donor, not the target SM-A315F A315FXXS5DXB1 vendor. Its ELF providers are useful for comparative analysis only; the workflow marks it `comparison-only` and does not claim exact vendor compatibility. Do not flash it as an SM-A315F vendor image.


- Compressed APEX containers are transactionally flattened to their embedded signed original_apex payloads before EROFS rebuild; see docs/apex-compatibility-repair.md. Original containers are backed up and SHA-256 checked.
- Framework DEX audit recognizes the DEX 041 extended 0x78-byte header instead of incorrectly rejecting it as a non-standard 0x70-byte header.
- These are System-tree changes. No unverified binary offsets are transplanted from the SM-A315G ColorOS donor, and no Vendor/kernel files are modified by this stage.


- Exact target vendor provenance and required extraction inventory: [docs/a315f-vendor-provenance.md](docs/a315f-vendor-provenance.md). The current Lumi image is A315G-only comparison evidence; the exact A315FXXS5DXB1 vendor has not yet been imported.


## 2026-12-05 — exact A315F provenance and capacity correction

The first complete One UI 9.5 host build finished successfully on the A315G-comparison workflow: EROFS LZ4HC level 12, output size 4,556,623,872 bytes, SHA-256 `d38db80bda541e3e34dd2c02310b026bcbcefd9445c2c9ea3adfffa5ce045a0e`; the post-build read-only mount and all 8,147 metadata entries passed. This is a host image-build result only, not a boot or flash result. The BPF stopgap was skipped because push/PR events do not populate `github.event.inputs`; the next workflow revision applies its declared default on those events.

An authentic Samsung FUS SM-A315F A315FXXS5DXB1 stock Vendor artifact is available (run `47381622264`), with Vendor SHA-256 `c0d3aabef74ae2d0562e172e721dbe7961a3227804b38bee81d3d931d20060e6`. Its LP metadata supersedes the historical 5,995,782,144-byte candidate: stock System is 4,282,175,488 bytes, so the 4,556,623,872-byte output is 274,448,384 bytes too large for the stock System partition. The stock main-group has 589,725,696 bytes of headroom; an aligned resize candidate is 4,557,111,296 bytes, but resize permission and flash readiness remain unverified until live-device LP metadata is captured.

The A315G comparison run also exposed three audit/tooling issues now corrected in the active branch: (1) Ubuntu 24.04 secilc 3.5 cannot parse Android 17 `nlmsg permissionx`; the workflow pins the matching signed secilc/libsepol 3.11-1 pair and scans active xperm rules against the verified A315F kernel capability; (2) the old VINTF inventory parsed unrelated Samsung XML files outside `etc/vintf`, falsely making VINTF incomplete; the matrix-aware parser is now VINTF-scoped; and (3) two exact-hash default-permissions XML syntax defects have semantics-preserving guarded repairs. Property-context repair is now evaluated against the exact A315F Vendor, not inferred from the A315G donor.

The exact A315F Vendor is mounted read-only for HAL/ELF/linker/APEX, VINTF, property-context, split-SELinux and pair assessments. No Vendor mutation, LP resize, flash, or physical boot is authorized by these static results. Keep the PR draft and do not merge to `main`.

## 2026-12-05 — exact A315F System repairs and Run 47521504743

The exact-target rebuild completed successfully on branch `a31-erofs-forensic-audit` (GitHub Actions run [47521504743](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47521504743)). The workflow job and both artifact uploads completed successfully; the GoFile mirror is [IOqlcLxu](https://gofile.io/d/IOqlcLxu). This is a host-built System image, **not a boot-tested or flash-ready ROM**.

### Reversible System-only repairs actually applied

- `system/etc/default-permissions/default-permissions-com.samsung.android.simagent.xml`: repaired the missing closing angle bracket. Before/after SHA-256 values and the original file backup are in `default-permissions-xml-repair.json`.
- `system/etc/default-permissions/default-permissions-com.samsung.petservice.xml`: removed two stray leading hyphens and normalized the standalone XML syntax. Before/after SHA-256 values and the original file backup are recorded.
- `system/system_ext/etc/selinux/system_ext_property_contexts`: removed the duplicate/conflicting System_ext prefix for `init.svc.vendor.wvkprov_server_hal`. The exact A315F Vendor defines this property as `vendor_wvkprov_prop`; the System_ext definition used `wvkprov_prop`. The transaction has a verified before-image backup and rollback evidence.
- No kernel, boot, DT, Vendor, ODM, firmware, VINTF, or signed APEX payload was modified. No files were deleted to reduce image size. The density stage reported `no-change`; density was not treated as a repair.

The split System/System_ext/Product + exact A315F Vendor CIL compile returned `PASS_ASSUMED_POLICY_VERSION` with secilc exit code 0. This is a static compile under the assumed policy version 31, not a running-device SELinux validation.

### Updated BPF gate — still BLOCKED

The fresh exact-target audit collected **47 BPF ELF objects**: 37 under System and 10 under the signed `com.android.tethering` APEX. It reports `INCOMPATIBLE_STATIC_REQUIREMENTS` for the A31 5.4-backport source comparison:

- Missing UAPI program types: `BPF_PROG_TYPE_FUSE`, `BPF_PROG_TYPE_SYSCALL`, `BPF_PROG_TYPE_TRACING`.
- Missing attach types: `BPF_CGROUP_INET_SOCK_RELEASE`, `BPF_TRACE_ITER`, `BPF_TRACE_RAW_TP`.
- Five helper IDs and seven helper prototypes are absent from the compared A31 source evidence. `CONFIG_KPROBES` and `CONFIG_NET_ACT_BPF` are disabled in the tracked defconfig; `CONFIG_FUSE_BPF` and `CONFIG_DEBUG_INFO_BTF` are not established.
- Correction to the first Run 47521504743 report: the ten tethering APEX objects use modern `.android_progs` and `.android_maps` ELF sections, not the legacy `.progs` / `maps` format. BTF confirms `bpf_prog_def` and `bpf_map_def` structures (180-byte records). The first parser incorrectly reported missing legacy/global metadata. The analyzer now recognizes these modern sections and reports `REVIEW_REQUIRED_MODERN_ANDROID_METADATA_UNPARSED` rather than a false metadata incompatibility; full modern record decoding remains pending.
The corrected kernel-version parser, Android SDK 37 gate, modern-section classification, and regression fixtures passed the BPF audit test suite (**25 tests**) and the full engine validation workflow (push run [47523706896](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47523706896), PR run [47523710616](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47523710616)). The full System rebuild with the corrected auditor is separately running as [47523686066](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47523686066); its result is not yet claimed here.
- Init evidence shows the APEX `mdnsd_netbpfload` service, a platform `bpfloader` service whose command is `/system/bin/false`, and a `wait_for_prop bpf.progs_loaded 1` path with no property setter found in the scanned init actions. The boot-chain report explicitly does not prove runtime execution.
- The guarded bpfloader stopgap made **no change** because the platform service is already stubbed; no loader was re-enabled and no BPF object was deleted.

This gate is not safe to close with a System-only guess. System files cannot add missing kernel verifier/UAPI/helper/BTF support. Do not advance the ordered HAL phase or remove mixed BPF objects until the exact booted-kernel configuration/runtime evidence and a tested safe loader path exist. The signed tethering APEX remains untouched.

### Hard Android 17 kernel-release gate (newly verified)

The GSI reports `ro.build.version.sdk=37` / Android 17. The A31 kernel source Makefile still identifies the actual kernel release as **4.14.186**; the branch name or backported BPF code does not change the kernel release returned by `uname`. The BPF auditor previously assumed 5.4.186; that assumption was wrong and has been removed. It now derives `VERSION`, `PATCHLEVEL`, and `SUBLEVEL` from the kernel Makefile and uses the AOSP `KVER(major, minor, patch)` encoding.

AOSP Connectivity `NetBpfLoad.cpp` explicitly requires Linux **5.4+ for Android 25Q2 (SDK 36+)** and, for Android V+, restricts supported kernels to its listed LTS release floors (including 4.19.236, 5.4.186, 5.10.199, 5.15.136, 6.1.57, 6.6 and 6.12). SDK 37 is newer than both gates; Linux 4.14.186 is outside the supported set. See the AOSP checks in [NetBpfLoad.cpp](https://android.googlesource.com/platform/packages/modules/Connectivity/+/5f020a5ab853acf2a5a3ece263de716987c3f0d0/bpf/loader/NetBpfLoad.cpp) around the kernel-version checks.

There is a second unresolved boot-chain issue: the System `load-bpf-programs` init action executes the `bpfloader` service and then waits for `bpf.progs_loaded=1`. The discovered service command is `/system/bin/false`, and the static init audit found no init action that sets the property. AOSP NetBpfLoad has a root-run path that hands off to `/system/bin/bpfloader`; its `done` mode sets `bpf.progs_loaded=1` after the handoff. The extracted Tethering APEX also declares a disabled, on-demand `mdnsd_netbpfload` service with `reboot_on_failure`. The exact SDK 37 service/import path still requires on-device validation, so this is recorded as an unresolved static boot-chain blocker, not proof that the service ran or rebooted the phone.

**Conclusion:** with the current Android 17 System and A31 4.14.186 kernel, Phase 1 cannot be certified or safely completed using System-only edits. Do not spoof the kernel version, disable the compatibility gate, delete BPF objects, or replace the loader with a no-op property setter. The required supported kernel release and a real compatible platform BPF loader must be resolved before moving to HAL.

### EROFS build and metadata verification

- Output: `system.img`, EROFS, **LZ4HC level 12**.
- Size: **4,556,623,872 bytes**.
- SHA-256: `0f26ef09b78578ad283fe810d236039d9e38e84adda94ddeb2a155efe154384b`.
- `fsck.erofs`: PASS; read-only EROFS mount: PASS.
- Full content/filesystem metadata comparison: **8,147 expected / 8,147 actual; 0 missing, 0 extra, 0 changed; hard-link groups and external links match**.
- The kernel-side EROFS evidence remains source/defconfig-only. No A31 runtime EROFS mount or Android boot test was performed. This run built LZ4HC only; the separate LZ4 output mode remains supported by the workflow and is not claimed as built in this run.

### Exact A315F stock LP capacity result

The authentic Samsung FUS A315FXXS5DXB1 LP metadata reference reports stock System size **4,282,175,488 bytes**. The built image exceeds it by **274,448,384 bytes**, so the image is **not flash-fit at the stock System size**.

The same reference LP metadata reports a `main` group maximum of 6,790,578,176 bytes, 6,200,852,480 bytes allocated and 589,725,696 bytes remaining. An aligned System resize candidate of 4,557,111,296 bytes fits that *reference* group and would leave 314,789,888 bytes. This is only a resize candidate: the metadata slot is the supplied reference's slot 0, not proof of the active slot or current live-device geometry. No resize was performed and flash readiness remains **NOT ESTABLISHED**.

Importantly, this reference layout does **not** prove a 5.9 GB System partition: the main-group headroom is only 589,725,696 bytes before any resize, and other logical partitions already consume most of the group. Do not shrink Vendor/Product/ODM or infer a 5.9 GB limit from backing-device size. A live `lpdump`/LP metadata capture is required before any capacity decision or resize.

### Artifacts

- `a31-system-image` — GitHub Actions artifact containing the rebuilt `system.img`.
- `a31-filesystem-verification` — machine-readable repair, BPF, HAL/ELF, VINTF comparison, exact-target Vendor provenance, LP capacity and metadata verification reports.
- GoFile mirror: https://gofile.io/d/IOqlcLxu

**Run result: CI SUCCESS; System repairs applied; EROFS metadata verification PASS; BPF compatibility BLOCKED; capacity BLOCKED at stock System size; flash/boot readiness NOT ESTABLISHED.** Keep the PR draft and do not merge to `main`.



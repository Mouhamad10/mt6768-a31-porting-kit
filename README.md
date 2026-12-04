# MT6768 / Galaxy A31 (SM-A315F) Porting Kit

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
behavior change, so it doesn't fit the Magisk-overlay model the rest of this kit uses.) The GSI engine itself does not modify the stock vendor; vendor-side incompatibilities are reported for a separate, explicitly authorized workflow.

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
| [`tools/`](tools/) | Boot-image/DT tools; bounded GSI ZIP/TAR/7z intake with exact member selection and Zstandard; OTA payload and raw/sparse dynamic-super LP extraction; read-only system_ext merge audit; tree metadata verification; Port Engine and vendor fstab/sepolicy helpers |
| [`gsi/`](gsi/) | 20-stage compatibility inventory, A31 target profiles, historical patch knowledge and pinned external-tool manifest |
| [`flashable/`](flashable/) | [TWRP-flashable zip](flashable/README.md) that disables a stale vendor fstab entry on an already-flashed `/vendor`, no re-flash needed |
| [`magisk/`](magisk/) | Touch watchdog and LTE-guard modules (no kernel change needed) |
| [`roadmap/`](roadmap/) | Feature targets: KernelSU, fast charge, NetHunter, EROFS, Windows-on-ARM drivers, 5.10 GKI |

## Source trees (full kernel sources, hosted separately)

This kit holds the **patches and documentation**, not gigabytes of upstream source. The full trees:

| Kernel | Base | Repo |
|---|---|---|
| **Atrocious V6** (daily driver, 4.14.186) | Samsung A31 4.14 | [`Mouhamad10/SM-A315F`](https://github.com/Mouhamad10/SM-A315F) (branch `A315FXXS5DXB1`) |
| **Lucreticus** (4.14.357 + eBPF backports) | stardustps mt6768 | [`Mouhamad10/kernel_samsung_mt6768-lucreticus`](https://github.com/Mouhamad10/kernel_samsung_mt6768-lucreticus) (branch `r1-Armaros`) |
| **A31 4.19 port** (this kit) | Xiaomi `fire` 4.19.325-cip @ `9937de9f6` | upstream [`mt6768-dev/android_kernel_xiaomi_fire`](https://github.com/mt6768-dev/android_kernel_xiaomi_fire) + apply [`patches/`](patches/) |
| **ROM** | One UI 8 port on stock A12 vendor | [`Mouhamad10/UN1CA`](https://github.com/Mouhamad10/UN1CA) (branch `sixteen`) |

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

## Current GSI Port Engine contract (authoritative as of 2026-12-04)

This section describes the **current** `.github/workflows/gsi-port.yml` implementation. Older dated development-log entries below are historical snapshots; where they describe ZIP output, ext4 output, older compression support, or an earlier feature scope, this section and the current workflow file take precedence.

### Target and non-goals

- Primary target profile: **Samsung Galaxy A31 SM-A315F**, MediaTek **MT6768 / Helio P65**, stock vendor baseline **Android 12 / A315FXXS5DXB1**, documented kernel baseline **4.14.186**.
- The workflow is a **system-image-only** pipeline. Its final image artifact is exactly **`system.img` in EROFS**. It does not produce a flashable ZIP, boot/vendor/odm image, super image, or full firmware package.
- EXT4 and EROFS are supported **source** filesystems for extraction/editing. The final output is EROFS only.
- The stock vendor is not silently modified by this GSI workflow. Vendor/HAL/RIL/audio/camera/sensor/kernel incompatibilities that require vendor, boot, DT, or kernel changes are findings for a separate, explicitly authorized workflow.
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
- **System partition capacity:** exact Samsung FUS SM-A315F / ILP / A315FXXS5DXB1 reference LP metadata reports 4,282,175,488 bytes for System. This supersedes historical 5,988,556,800 and 5,995,782,144-byte candidates for that firmware. It is a firmware-reference measurement only; capture live-device `lpdump` and `blockdev --getsize64` before resizing or flashing.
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

### 2026-12-04 — EROFS-only output, fatal boot signatures and bounded evidence consistency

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


## A31 Lumi vendor ↔ GSI bridge (separate, opt-in workflow)

The vendor is now handled by a **separate GitHub Actions workflow**, not by silently changing the
system-only EROFS pipeline:

- Workflow: `.github/workflows/vendor-lumi-gsi-bridge.yml`
- Tool: `tools/vendor_gsi_bridge.py`
- Tests: `tests/test_vendor_gsi_bridge.py`

The workflow downloads the `vendor-lumi-ext4-v1` release asset
(`vendor_a31_lumi.img.gz`), verifies its pinned SHA-256, downloads the selected RAW GSI
(default: the One UI 9.5 EXT4 source), extracts both filesystems on the GitHub runner, and
cross-audits vendor properties, fstab mount declarations, VINTF C2 `default0` entries and
SELinux CIL inventory.

**Automatic vendor mutation is deliberately narrow:** it may copy
`/vendor/etc/media_profiles_V1_0.xml` to `/vendor/etc/media_profiles_vendor.xml` only when
the GSI explicitly references the latter path, the destination is absent, and the donor XML
parses successfully. Existing files are never overwritten. The workflow publishes a separate
EXT4 vendor image plus SHA-256 and a forensic report; it does not flash anything or alter the
phone.

Fstab, VINTF, SELinux, HAL, ELF, DEX, BPF, APEX, package and metadata changes are reported for
evidence-based review, not blindly applied. Historical ColorOS17 offsets and SM-A315G results
are not assumed to match the SM-A315F vendor or One UI 9.5 binaries. The system image continues
through the existing system-only EROFS workflow independently.


### Pair assessment and forensic outputs (2026-12-04)

- Added `tools/a31_pair_assessment.py` (read-only) to compare the extracted pair against the explicit SM-A315F / kernel 4.14.186 target profile. It records vendor fingerprint/model variant, system SDK vs vendor VNDK, required SELinux mapping, compressed/flat APEX inventory, Android 17 kernel-sensitive ELF hashes/build IDs, media-profile references, VINTF C2 candidates, fstab logical mounts, and unknown vendor platform GIDs.
- Added integration tests for the A315G-vs-A315F mismatch, SDK 37 vs VNDK 31, mapping presence, and the no-auto-mutation contract.
- The bridge workflow now runs the existing system/vendor ELF tree audits, cross-tree property-context audit, and static VINTF inventory, and publishes those reports with the vendor image.
- **Image integrity correction:** ext4 fsck and a read-write mount can update journal/superblock metadata even when no file patch is applied. If the bridge reports zero mutations, the workflow now restores the exact original vendor image and verifies the output SHA-256 equals the source SHA-256. No metadata-only "modified" vendor image is presented as a patched result.
- Android SDK 37 with vendor VNDK 31 and the historical SM-A315G vendor fingerprint are review signals, not automatic proof of boot failure. Exact BPF/libc patching still requires per-file SHA-256, ELF build-id, architecture, and expected instruction bytes; no historical binary offsets are applied automatically.


### Confirmed One UI 9.5 boot-critical property-context repair

The One UI 9.5 / SDK 37 GSI and Lumi vendor pair were scanned together. The audit found the same exact property prefix in two files with different SELinux types:

- `system/system_ext/etc/selinux/system_ext_property_contexts`: `init.svc.vendor.wvkprov_server_hal ... wvkprov_prop:s0`
- `etc/selinux/vendor_property_contexts`: `init.svc.vendor.wvkprov_server_hal ... vendor_wvkprov_prop:s0`

The vendor CIL declares `vendor_wvkprov_prop` and grants the `bsd_31_0` read rule; the vendor init tree also declares `vendor.wvkprov_server_hal`. The guarded transaction removes only the duplicate system_ext property-context line, leaves the vendor context and CIL untouched, records the original SHA-256, and stores a rollback backup. The post-patch cross-tree audit reports zero duplicate prefixes and zero parse errors. This directly addresses the previously observed init property-area fatal error; it is not a general SELinux permissive change.

GitHub Actions run #47299303600 completed with an EROFS `system.img` using LZ4HC level 12 (4,556,623,872 bytes; SHA-256 `aa7770b32064c8f9afe2478fff791ff8287571faa1416d8e002711712b941409`). `fsck.erofs` and tree-metadata verification passed. The cross-tree property-context audit now reports 2,209 rules, zero parse errors and zero duplicate/conflicting prefixes. VINTF static inventory is complete (648 system entries, 107 vendor entries, 35 shared, 69 vendor-only) with zero XML parse errors. The output from that historical run was not marked flash-ready because capacity was then unverified and no physical-device boot test had been run. Later FUS firmware metadata resolves the reference System size to 4,282,175,488 bytes, but live-device LP metadata and boot remain unverified.

The Lumi EROFS release labelled SM-A315F still exposes A315G vendor/ODM DLKM fingerprints. Keep that cross-variant risk explicit; do not assume the release label alone proves A315F modem/HAL equivalence. The VINTF comparator was also narrowed to actual `etc/vintf` XML so unrelated Samsung configuration XML no longer creates false parse failures.

The EXT4 Lumi release is treated as an A315G-fingerprint donor, not as a proven A315F target vendor. Its workflow defaults to audit-only; an explicit manual dispatch must both enable donor editing and acknowledge the cross-variant risk. The separate A315F-labelled EROFS release is also fingerprint-checked before it is used as the system-policy reference.

The public A31 kernel source baseline `A315FXXS5DXB1` declares `POLICYDB_VERSION_MAX=31` and `POLICYDB_VERSION_XPERMS_IOCTL=30` in `security/selinux/include/security.h`. The One UI GSI's FCM `kernel-sepolicy-version` must therefore be no greater than 31 for this kernel baseline. The split-CIL compile audit is being run against the exact GSI/vendor pair; host compilation and target-kernel policy loadability are tracked separately.


## One UI 9.5 / Android 17 — current verified A31 port state (2026-12-04)

This section supersedes older status snapshots where the same source image or vendor
fingerprint was described less precisely. Target remains **SM-A315F / MT6768 /
Kernel 4.14.186**. Historical A315G port results are references only.

### Exact One UI 9.5 source identity

| Field | Verified value |
|---|---|
| Pixeldrain source ID | `TsrGCVBL` |
| Downloaded intake SHA-256 | `5597c5ee62415174ea223dcb6e7ff7cd050eec917e03bbb2637bce01e1d67031` |
| Selected member | `system.img` |
| Normalized EXT4 system SHA-256 | `1cd493bd43fedaa7932c7d9b6825e90b28752049c9040d1a494f3687c1661a39` |
| One UI version | `ro.build.version.oneui=90500` (One UI 9.5) |
| Android SDK / release | `37` / Android 17 |
| Incremental | `S948BXXU6ZZKN` |
| System fingerprint | `samsung/m3qxxx/qssi_64:17/CP4A.261205.008/S948BXXU6ZZKN:user/release-keys` |
| Model | `SM-S948B` |
| Security patch | `2026-11-05` |

The namespaced `ro.system.build.fingerprint` and
`ro.product.build.fingerprint` are present and agree. The unqualified
`ro.build.fingerprint` key is absent. This is a Samsung SM-S948B/QSSI donor system,
not an A31-built system.

### Latest System image artifact

System port run [#43 / 47363714599](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47363714599)
completed successfully:

- Output: EROFS `system.img`, LZ4HC level 12.
- Size: 4,556,623,872 bytes.
- SHA-256: `1bdf4799b525c9954b3c3872fe5b517d3657f69ec22e93c5ed1b9b440347adfe`.
- `fsck.erofs`: PASS.
- Metadata re-extraction comparison: 8,147 expected/actual entries; zero missing,
  extra or changed entries; hard-link groups matched.
- No physical boot test was performed.

The output's own report says `capacity_verified=false` and the target profile keeps
`system_partition_limit_bytes=null`. Historical notes contain two conflicting capacity
candidates (5,988,556,800 and 5,995,782,144 bytes); neither is accepted as the exact
SM-A315F LP limit. Do not mark the image flash-ready until the exact target `super`
LP metadata or live logical block size is verified.

### Exact System modifications — no unverified bulk edits

Two guarded changes are present in the latest System output:

1. `ro.sf.lcd_density=420` in `system/build.prop` only.
2. Removed the duplicate System property-context entry for
   `init.svc.vendor.wvkprov_server_hal` from
   `system/system_ext/etc/selinux/system_ext_property_contexts`, preserving the
   Vendor definition `u:object_r:vendor_wvkprov_prop:s0`. The repair is hash/path
   guarded, backed up and post-validated; the cross-tree audit reports zero duplicate
   prefixes and zero parse errors.

The 20-stage compatibility engine is not 20 automatic repair stages. In the latest run:
Stage 1 applied density; stages 2–4, 6–11, 13–14, 16–17 and 19–20 were
`needs-review`; stages 5 and 15 were `audit`; stages 12 and 18 were
`not-applicable`. The separate WVKPROV transaction is not counted as one of those
20 stages. No HAL libraries, APEX payloads, VINTF manifests, init services, linker
namespaces, file contexts, fstab entries, platform GIDs, or Vendor files were changed.

### Vendor identity — still a hard compatibility blocker

The EROFS asset is labelled A315F, but its internal Vendor/ODM-DLKM fingerprint is
`A315GXXU5DXJ1`. The target is SM-A315F and the required matching vendor baseline is
`A315FXXS5DXB1`. The current Vendor reference therefore remains **cross-variant**;
do not flash it or use its binary offsets as A315F proof.

- Vendor EROFS asset SHA-256:
  `b9957bf18f2978da8009b7a3d8f20e578eadf72a832fb863fe85af75e6f3c34d`.
- Vendor image size: 457,768,960 bytes.
- The independent vendor bridge audit records zero Vendor mutations and restores/verifies
  the original image hash.
- Vendor SDK/VNDK evidence: System SDK 37 vs Vendor VNDK 31; this is a review gap,
  not a stand-alone proof of boot failure.

### SELinux: compiler success is separate from target-kernel support

The target kernel source `SN-Abdullah-Al-Noman/SM-A315F`, ref
`A315FXXS5DXB1`, confirms `POLICYDB_VERSION_MAX=31` and no
`netlink_xperm` capability or non-ioctl xperm decision path. The audit uses the signed
Ubuntu SELinux userspace `secilc/libsepol 3.11-1` pair so Android 17 CIL syntax is
understood; Ubuntu 24.04's stock `secilc 3.5` rejects `nlmsg` syntax before a
target-kernel conclusion can be made.

Previous forensic run [#68 / 47335060130](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47335060130)
was an **audit execution pass with compatibility blockers**, not a green compatibility
result. It compiled a 2,068,981-byte policy at explicit fallback policy version 31;
exact FCM kernel policy version was absent. Its first scanner found the
`netlink_xperm` policycap but no active `allowx` rule, and therefore classified
target feature use as unverified. The VINTF XML parse completed with zero parse errors;
the 69 donor-only entries explain the comparator's non-zero finding exit code and are
not XML parse failures. The cross-variant Vendor mismatch remained a blocker.

PR #15 refines the scanner: it distinguishes a policycap or unused declaration from
active `nlmsg` xperm rules, and keeps unclassified xperm references explicitly
unverified. This is grounded in the previous A31 boot log, where the kernel logged
unknown policy capability 9 but continued loading SELinux. A declaration-only
capability is not automatically a runtime dependency; active `nlmsg` allowx rules
remain incompatible with this 4.14 target. The new PR #15 forensic run is
[run #80 / 47373662337](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47373662337);
its final artifact/report must be checked before changing the SELinux status.

### Cross-tree findings still awaiting targeted repair

- System ELF inventory: 2,160 files / 494 SONAME groups.
- Vendor ELF inventory: 1,299 files / 435 SONAME groups.
- VINTF inventory: 648 System entries, 107 Vendor entries, 35 shared,
  69 Vendor-only; zero XML parse errors. This is static inventory, not full
  `checkvintf` or runtime service-registration proof.
- 53 APEX packages; 15 compressed payloads still need manifest/signature/ELF
  dependency and apexd activation analysis.
- 50 BPF-related files/candidates remain for Kernel 4.14.186 compatibility analysis.
- Three Vendor-prefixed platform.xml GIDs still need exact A315F group/AID resolution.
- Logical `vendor` and `product` fstab entries must not be changed without exact
  target LP metadata and boot-layout evidence.
- `epoll_pwait2` syscall 441 was introduced in Linux 5.11; the target 4.14 kernel
  lacks it. The three flagged One UI libc files have recorded SHA-256/build IDs in
  the forensic notes; no historical ColorOS offset has been transplanted.
- No kernel, boot, Vendor, modem, ODM-DLKM or firmware modification is part of this
  System-only stage.

### Required order from this state

1. Finish PR #15 forensic SELinux audit and inspect its JSON evidence; keep
   `PASS_ASSUMED_POLICY_VERSION` distinct from exact FCM validation.
2. Analyze One UI `netbpfload`, BPF objects, `libservice-connectivity.so`,
   `libnetd_updatable.so`, and libc syscall call paths using exact hashes,
   ELF Build IDs, architecture and disassembly. Do not apply ColorOS offsets.
3. Complete ELF `DT_NEEDED`/SONAME and linker namespace mapping before any library copy.
4. Extract and verify compressed APEX payloads; resolve the three platform GIDs against
   the exact A315F vendor.
5. Obtain authentic `A315FXXS5DXB1` Vendor/firmware and compare modem, HAL,
   vendor_dlkm, odm_dlkm, fstab, VINTF and SELinux. The current A315G-fingerprint
   Lumi Vendor remains audit-only.
6. Verify exact System LP capacity, then perform a controlled A31 mount/boot test and
   collect fresh ramoops. No flash readiness or boot success is claimed now.


### A315F LP metadata recovery and System capacity blocker — 2026-12-04

The exact Samsung FUS AP package was reprocessed in run [#14 / 47381622264](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47381622264).
Its `super-extraction-report.json` proves the stock LP metadata copy 0 layout:
`super=6,794,772,480` bytes; alignment `1,048,576`; group `main`
maximum `6,790,578,176` bytes; allocated `6,200,852,480`; headroom
`589,725,696` bytes. The group contains system `4,282,175,488`, vendor
`793,567,232`, product `1,120,759,808`, and odm `4,349,952` bytes.

Run #60 System image is `4,556,623,872` bytes, so it exceeds the current System
logical partition by `274,448,384` bytes. The 1 MiB-aligned resize candidate is
`4,557,111,296` bytes, requiring `274,935,808` bytes of group growth and leaving
`314,789,888` bytes under the stock `main` group maximum. This proves the candidate
fits the **stock FUS group ceiling**, not that the current phone has the same LP metadata.
No resize, super repack or flash was performed. Live-device `lpdump`, active
`blockdev --getsize64`, metadata slot, group maximum and alignment remain mandatory.
The current image remains blocked for the current partition and is not flash-ready.

Forensic run [#96 / 47380918592](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47380918592)
completed static audit execution successfully against the exact A315F pair, then
correctly failed the compatibility gate on the current-partition oversize. The
group-aware capacity code in this branch now reports the aligned resize candidate
and remaining group headroom separately; a candidate never sets `flash_ready=true`.


### Exact Samsung FUS source and next targeted System repairs

The recovered source is pinned more tightly than the earlier Vendor release:
- Model/region/build: `SM-A315F / ILP / A315FXXS5DXB1`.
- Firmware version tuple: `A315FXXS5DXB1/A315FOJM5DXB1/A315FXXS5DXB1/A315FXXS5DXB1`.
- SamLoader: pinned `2.2.0`; no IMEI or serial was used.
- Firmware ZIP SHA-256: `b607f00476451603ed4d761788e2de86c9c4ea264e9e111170b4b049955d2591`.
- AP package: `AP_A315FXXS5DXB1_CL25681560_QB76737892_REV00_user_low_ship_MULTI_CERT_meta_OS12.tar.md5`.
- AP SHA-256: `d5df32f1a536e8cc6f525c4c2d74dab41ceee09216ae5a01012bd1e649305774`.
- Extracted Vendor SHA-256: `c0d3aabef74ae2d0562e172e721dbe7961a3227804b38bee81d3d931d20060e6`.
- FUS run #14 artifact includes the exact Vendor image, provenance JSON and full LP group report.

The remaining System-side candidates are not being patched by filename guesswork. A new
read-only tool, `tools/a31_targeted_compat_evidence.py`, is wired into the exact-pair
forensic workflow. It collects only evidence for the known candidates:
1. The three `vendor_*` GIDs declared by One UI `platform.xml`, checked against the
   exact A315F Vendor group/passwd/config files.
2. The `IComponentStore/default0` manifest, matching Vendor init service and actual
   C2 service binary strings/build identity.
3. System BPF object ELF machine/sections/hashes, `bpfloader` and `netbpfload`
   presence, and all BPF-related init RC declarations.
4. Undefined `epoll_pwait2` dynamic imports across native System/Vendor ELF files,
   plus the actual runtime APEX libc and selected Tethering APEX binaries/libraries.
5. The 15 compressed APEX archive members, payload sizes and manifest/public-key
   presence.

This tool is read-only. It does not disable services, delete GIDs, remove C2 instances,
patch libc, strip BPF objects, unpack/re-sign APEX files or mutate Vendor. Those repairs
will be considered only after the exact evidence identifies a real A31 incompatibility.


### Compatibility-engine false-positive corrections and two remaining XML repair candidates

The 20-stage engine was corrected using the actual run #60 findings:
- Stage 6 now treats `ro.vndk.version` as Vendor-scope data and recognizes partition-scoped
  `ro.product.*` / `ro.*.build.fingerprint` values instead of reporting absent legacy
  unqualified keys as System defects.
- Stage 8 resolves Android absolute paths against the extracted System tree and classifies
  `/vendor`, `/odm`, `/apex`, `/data`, `/storage`, and DLKM targets as external mount
  points. The 52 old “dangling” links were predominantly valid mount/APEX aliases, not
  files to delete or recreate.
- Stage 20 separates multi-root Samsung data files (ADP/ASKS/RPAB/protection-list family)
  and empty placeholders from malformed standard XML documents. It no longer labels all
  of them as the same XML parse failure.

Two standard default-permission XML files remain genuine repair candidates in run #60:
`default-permissions-com.samsung.petservice.xml` (malformed XML declaration) and
`default-permissions-com.samsung.android.simagent.xml` (unclosed token). The targeted
evidence tool now captures their exact raw text, SHA-256 and parser error. No automatic
closing tags, permission grants or deletions are applied until the raw bytes are reviewed.


The exact-pair forensic workflow now downloads FUS run #14's `a31-a315f-stock-vendor`
artifact (not the earlier Vendor-only artifact) and validates its
`super-extraction-report.json` before using it. `tools/system_capacity_audit.py`
takes that report via `--lp-report`; the System partition size, `main` group maximum,
group allocation and alignment are therefore read from the pinned AP's LP metadata at
audit time. The profile copy remains an offline fallback, not the authoritative CI
capacity source. A missing, malformed or non-PASS LP report fails closed.


The forensic gate now distinguishes three separate states:
- `fits_current_system_partition`: whether the image fits without resizing (currently false).
- `compatibility_gate_passed`: may pass conditionally when the exact stock FUS LP group has enough space for the aligned resize candidate.
- `flash_ready`: always false from a capacity-only audit. The report sets
  `resize_required=true` and `deployment_status=REQUIRES_LP_RESIZE_AND_LIVE_METADATA_CONFIRMATION`
  for this image. Live-device LP metadata, actual mapper size, resize execution and a
  successful boot test are still required. A green conditional compatibility gate is
  not a flash authorization.


### Exact A315F stock-pair forensic rerun — run #140 / 47388650244 (2026-12-04)

This run supersedes the earlier cross-variant Lumi-only Vendor audit for the
SM-A315F pairing. It used the authentic Samsung FUS AP-derived Vendor for
`A315FXXS5DXB1` and the One UI 9.5 / Android 17 System image from run
`47378564396`. Both source images were checked by SHA-256 and inspected read-only;
the workflow made **zero System/Vendor image mutations**.

Pinned A315F Vendor evidence:
- Firmware tuple: `A315FXXS5DXB1/A315FOJM5DXB1/A315FXXS5DXB1/A315FXXS5DXB1`.
- Vendor image size: `793,567,232` bytes.
- Vendor SHA-256: `c0d3aabef74ae2d0562e172e721dbe7961a3227804b38bee81d3d931d20060e6`.
- Vendor fingerprint: `samsung/a31xx/a31:12/SP1A.210812.016/A315FXXS5DXB1:user/release-keys`.
- LP metadata source: exact FUS AP, metadata slot 0, SHA-256
  `5d041ddb7313b76b4efd7c80642ed6a188f4ab4e2ae2c4359c04128b0017a68f`.

Run result:
- Audit execution: `PASS`.
- Static compatibility gate: `PASS` **conditionally**, with assumptions.
- A31 pair identity: complete; System SDK 37 / Vendor VNDK 31; cross-variant mismatch false.
- SELinux: host secilc 3.11 compile passed at policy version 31, but version 31 remains an explicit fallback, not exact FCM proof. The scanner found policycap/`nlmsg` token declarations but no active `allowx`-family rule; runtime dependency is therefore unproven, not proven absent.
- Vendor/System property bridge: readable, zero read errors, zero mutations, zero conflicting property keys.
- VINTF static XML: comparison complete, zero parse errors, 69 donor-only entries. This is not runtime HAL registration proof.

#### Capacity is still a deployment blocker

The image is `4,556,623,872` bytes; the stock FUS System logical partition is
`4,282,175,488` bytes. It is therefore **274,448,384 bytes too large** for the
current System partition. The stock `main` group has `589,725,696` bytes of
headroom; a 1 MiB-aligned System resize candidate is `4,557,111,296` bytes,
which would leave `314,789,888` bytes of group headroom. This is only a stock-FUS
resize candidate. Live-device `lpdump`, metadata slot, active mapper size and
group layout have not been verified; no resize was performed. `flash_ready=false`.

#### New targeted evidence (read-only; not yet repaired)

- `platform.xml` declares `vendor_flush_group` and `vendor_secdir`; both are
  present in the exact Vendor `etc/group` and `etc/passwd`.
- `vendor_dsms` is declared by the System permission
  `com.samsung.android.dsms.permission.ACCESS_LOGS`, but no matching Vendor
  group/passwd declaration was found. This is a concrete unresolved GID candidate;
  do not invent a numeric GID or add a group until the Samsung A315F account mapping
  and service ownership are verified.
- Two default-permission XML files are genuinely malformed:
  - `system/etc/default-permissions/default-permissions-com.samsung.android.simagent.xml`,
    SHA-256 `6798c12f9d88aa308dffc2b196a39354ddcbc0570ee7a4c64974b2a7f1a3cfa3`;
    parser reports an unclosed token at line 9. The captured raw file ends with
    `</exceptions` (missing closing `>`).
  - `system/etc/default-permissions/default-permissions-com.samsung.petservice.xml`,
    SHA-256 `6cc1956eee6c4d39170e061010249d53babb5c3b9b5514f6ee0a4cffb69a6fa5`;
    parser rejects the XML declaration at line 1 and the body contains leading
    hyphen characters before the root/exception tags. The intended permission entries
    must be preserved exactly if this file is normalized.
- A VINTF manifest declares Codec2 `IComponentStore/default0`. The matching init
  files and binaries were inventoried, but no candidate binary contains the literal
  `default0` string. The evidence tool deliberately made no manifest/service change;
  actual service instance registration still requires runtime proof.
- 37 System BPF ELF objects were inventoried, including BTF/BTF.ext evidence.
  This confirms object presence/format only; it does not establish that the A31
  4.14.186 verifier can load them.
- 4,298 native ELF files were scanned for undefined dynamic imports of
  `epoll_pwait2`; none were found. The symbol is exported by System libc and the
  runtime libc payload was extracted for read-only analysis. This does not rule out
  raw syscall use or prove all execution paths are safe on 4.14.186.
- The APEX payload inspection was read-only. No APEX was replaced, re-signed or
  activated.

The run artifact is
`a31-a315f-stock-vendor-audit-oneui95-a315f-stock` (42 files; includes exact
source hashes, LP report, pair assessment, VINTF, property bridge, SELinux,
capacity and targeted evidence JSON).

#### Next repair sequence

1. Normalize the two malformed default-permission XML files using exact input-hash
   guards, preserve every existing permission node, and validate XML plus a semantic
   before/after permission-set diff. Do not add permissions.
2. Resolve `vendor_dsms` against authentic A315F account/service ownership; only
   add a group if the original numeric ID and required service ownership are proven.
3. Determine whether `default0` is actually registered at runtime before editing the
   VINTF manifest or init services.
4. Continue BPF compatibility analysis against the exact 4.14.186 kernel; no BPF
   object stripping or kernel changes are authorized in this System/Vendor phase.
5. Obtain live LP metadata before any resize. The current System image remains
   non-flash-ready and has not been boot-tested.


### Latest exact-pair rerun — run #141 / 47390394110 (2026-12-04)

The corrected scanner and authentic Samsung FUS A315F Vendor workflow completed with `AUDIT_COMPLETE_WITH_ASSUMPTIONS`: audit execution PASS, compatibility gate PASS, pair assessment COMPLETE.

- Vendor fingerprint: `samsung/a31xx/a31:12/SP1A.210812.016/A315FXXS5DXB1:user/release-keys`; cross-variant mismatch false.
- SELinux host compile PASS; 2,068,981-byte policy; policy version 31 is an explicit fallback because exact FCM version is absent. Corrected scanner: target-kernel feature compatible true, zero unsupported features, no active nlmsg allowx-family rule detected.
- SDK 37 / VNDK 31 remains an ABI/linker investigation item.
- Property bridge: zero read errors, zero mutations, zero conflicting keys. VINTF: complete, zero XML parse errors, 69 donor-only entries.
- System image: 4,556,623,872 bytes; SHA-256 `8d790297213d240a870713be435646f043c34bb63d0ddf415d98aa8d3efc5cf6`.
- Current System partition: 4,282,175,488 bytes; oversize 274,448,384 bytes. Stock main group headroom 589,725,696 bytes; aligned resize candidate 4,557,111,296 bytes, leaving 314,789,888 bytes.
- Live-device LP metadata, active mapper size and metadata slots remain unverified. No resize occurred; `flash_ready=false`; physical boot NOT_ASSESSED.

Run artifact: [a31-a315f-stock-vendor-audit-oneui95-a315f-stock](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47390394110).


### Exact-hash default-permissions XML repair — 2026-12-04

The exact-pair targeted audit exposed two malformed One UI 9.5 files. A guarded repair tool is now integrated into the image-build pipeline after the WVKPROV property-context repair and before the read-only audits:

- `tools/default_permissions_xml_repair.py`
- `tests/test_default_permissions_xml_repair.py`

Only the two exact source SHA-256 values recorded in the forensic report are eligible:
- `default-permissions-com.samsung.android.simagent.xml`: append the missing final `>` to `</exceptions`.
- `default-permissions-com.samsung.petservice.xml`: remove the two stray leading hyphens before `<exceptions>` and `<exception>`, and normalize invalid XML declaration value `standalone="true"` to the XML-defined `standalone="yes"`.

The script defaults to dry-run, requires explicit `--apply` and a backup directory for mutation, verifies the exact input hash and exact edit counts, parses the result, and compares permission nodes and exception package names before/after. Writes are atomic and preserve file metadata/xattrs; failures roll back from the original bytes. A hash mismatch is review-only and is never patched.

The GSI build workflow now uses the authentic Samsung FUS SM-A315F Vendor artifact rather than the older A315G-fingerprint Lumi donor for cross-tree property-context checks. The default FUS artifact run ID is `47381622264`; because GitHub Actions artifacts expire, the manual `vendor_fus_run_id` input must be refreshed when a new verified FUS extraction is produced. The exact provenance, firmware tuple, Vendor SHA-256 and LP metadata are verified before the Vendor tree is used.

The new image build is currently running; do not treat the XML fixes as present in a rebuilt image until that run's repair report, filesystem verification and output SHA-256 are reviewed.


### VINTF matrix-aware compatibility gate — 2026-12-04

The earlier 69-entry donor-only count came from a raw XML inventory that mixed framework compatibility-matrix requirements with manifest declarations. It is **not** a compatibility verdict and must not be interpreted as 69 missing or extra HALs.

`tools/vintf_compare.py` now preserves manifest vs compatibility-matrix roots, optionality, exact/regex instances, HIDL/AIDL version constraints, framework/device matrix type, and matrix FCM level. It checks:
- System framework-matrix requirements against the exact A315F Vendor device manifest.
- Vendor device-matrix requirements against the System framework manifest when a device matrix exists.
- Required vs optional missing HALs, version-range mismatches, transport mismatches and unclassifiable syntax.
- Vendor manifest `target-level` against the System framework matrix `level`; if the level is absent/ambiguous or no matching matrix exists, the result remains UNVERIFIED rather than comparing every FCM level indiscriminately.

The forensic gate now fails closed on VINTF matrix FAIL, INCOMPLETE or UNVERIFIED states. `PASS_WITH_PARTIAL_COVERAGE` is accepted only when required matrix HALs match, with an explicit warning for optional omissions or absent device-matrix coverage. This remains a static approximation, not a substitute for Android `checkvintf` or runtime service registration.

The default-permissions repair is now a preflighted all-or-nothing transaction: both candidate files and all postconditions are checked before either is changed; hash mismatch, invalid XML, symlink or backup collision prevents all writes. Backups are created before mutation, and rollback is attempted for any failed write.


### VNDK 31 presence confirmed in the audited System tree

The audited System APEX inventory includes `system/apex/com.android.vndk.v31.apex` (alongside v30, v32, v33 and v34), while the authentic A315F Vendor reports `ro.vndk.version=31`. Therefore the concern is **not** that the System tree lacks a VNDK 31 APEX. The remaining SDK 37 / Vendor VNDK 31 work is to verify the actual VNDK 31 payload contents, linker namespace search paths and Vendor `DT_NEEDED`/symbol resolution against that payload. Presence alone is not a runtime ABI pass.


AOSP match-rule corrections applied after checking the current official VINTF specification:

- The Vendor manifest `target-level` must exactly match the selected framework matrix `level`; the comparator does not merge unrelated FCM levels.
- HAL version matching uses the provider's supported upper version against the matrix's minimum requested version; the matrix upper bound is informational. Multiple matrix versions are OR alternatives; required interface instances are checked individually.
- For System SDK 36+ (Android 16 and later), `optional="true"` is not honored by VINTF. This target is SDK 37, so those HAL entries are treated as required. If System SDK cannot be read, optional entries are also treated as required (fail closed).
- The result remains HAL-only static coverage. Kernel, SEPolicy, VNDK, System SDK matrix, AVB and runtime service registration are explicitly listed as unassessed; a HAL match is not a full `checkvintf` pass.


### Resized-device capacity override, BPF and RAM-console scope — 2026-12-04

The stock Samsung FUS LP report is retained as an immutable **firmware reference**, not treated as the current layout of a phone that has already had its partitions resized or repartitioned. The forensic workflow now accepts an optional system_partition_limit_bytes input. When supplied, that exact positive byte value overrides only the current logical System partition limit used for the image-fit calculation. The report records capacity_evidence_level=operator_supplied_not_independently_verified, preserves the original FUS limit separately, and deliberately disables resize-candidate math because the FUS group allocation cannot be assumed to describe a modified phone. This override never sets flash_ready; use the actual device lpdump, active /dev/block/mapper/system* size and LP group metadata before resizing or flashing.

Important distinction: the size of the whole super block device (about 6.7 GB in the audited FUS reference) is not the same as the current system logical-partition size. Removing the product logical partition can release space to the LP group, but the available amount depends on the phone's actual metadata slot, group maximum, allocated partitions, alignment and any reserved space. Shrinking/rebuilding Vendor is a separate operation; changing the Vendor filesystem format or merely compressing an image does not automatically return LP extents to System. This System-only workflow does not silently alter Vendor or LP metadata.

#### BPF / netfilter: System payload versus kernel implementation

Android can store precompiled eBPF objects under /system/etc/bpf/, and its userspace loader/library can live in System or an APEX. Those are legitimate System-side components. They are not substitutes for the kernel VM, verifier, helpers, maps, cgroup hooks, netfilter match implementation or kernel configuration. A System-only port can only use BPF features that the running target kernel already implements; changing the loader or object may make a compatible subset work, but cannot add a missing kernel helper or verifier feature.

The exact public SM-A315F 4.14.186 a31_defconfig at SN-Abdullah-Al-Noman/SM-A315F:A315FXXS5DXB1 enables the Android traffic-monitor baseline flags: CONFIG_CGROUP_BPF=y, CONFIG_BPF=y, CONFIG_BPF_SYSCALL=y, CONFIG_NETFILTER_XT_MATCH_BPF=y, and CONFIG_INET_UDP_DIAG=y; it also enables CONFIG_BPF_JIT_ALWAYS_ON=y. This is positive config evidence, not proof that every SDK 37 BPF object can load. The One UI System audit found 37 BPF ELF objects, some with BTF/BTF.ext sections, but did not run them through the A31 verifier. Android's current Connectivity netbpfload source enforces a 5.4 kernel minimum for 25Q2-era builds; the A31 4.14.186 baseline is below that gate. Therefore do not copy newer BPF kernel code into System, delete objects wholesale, or weaken loader checks. Next work is per-object instruction/helper/map/relocation analysis and runtime verifier evidence; a kernel backport is a separate kernel-source change if a required feature is genuinely missing.

References: AOSP eBPF loader and System object layout; AOSP traffic-monitor kernel config requirements; AOSP Connectivity netbpfload kernel-version checks.

#### RAM console files are kernel-side, not System-side

The repository's RAM-console records are kernel patches, not Android ramdisk or System payload patches. In particular, patches 0020–0023 add/enable the MediaTek RAM console, replace the old mboot-params path for Samsung LK reboot-reason data, and connect watchdog/pwrap behavior; patches 0026 and 0028–0029 add AEE/ram-console compatibility and early sec_log console capture. They change kernel drivers, Kconfig, reserved-memory/logging paths and kernel initcall timing. They cannot be implemented by editing system.img; do not transplant these patches into GSI files. They are useful when analyzing boot evidence, but require the matching kernel tree, DT/reserved-memory layout and bootloader handoff.

#### Current System repair boundary

Already applied and hash-verified in the rebuilt System tree: the two malformed Samsung default-permissions XML repairs and the duplicate WVKPROV property-context prefix repair. Still evidence-only: the vendor_dsms group mapping, the Mosey VINTF requirement, Codec2 default0, BPF object compatibility, VNDK payload/linker namespace resolution and runtime HAL registration. No numeric group ID, HAL declaration, permissive SELinux rule, or binary edit may be invented to make a static gate green.

### Rebuilt System image with exact SM-A315F Vendor — Run 47398086048

- Build workflow: [A31 GSI Port Engine run 47398086048](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47398086048) — completed successfully.
- Vendor source: Samsung FUS, model SM-A315F, firmware `A315FXXS5DXB1`, region ILP; Vendor image SHA-256 `c0d3aabef74ae2d0562e172e721dbe7961a3227804b38bee81d3d931d20060e6`. No A315G donor used for this build.
- Output: EROFS `system.img`, LZ4HC level 12, 4,556,623,872 bytes; SHA-256 `c6085c0dd06b1b69e365be860df0bdb88c506e90e5cda6eafcba6f6e5acda8f4`.
- `fsck.erofs`: PASS. Metadata verification: 8,147 expected entries, zero missing, zero extra, zero changed. System tree audit: 7,266 files, 2,160 ELF objects, zero audit errors.
- Exact-hash default-permissions repairs applied to `default-permissions-com.samsung.android.simagent.xml` and `default-permissions-com.samsung.petservice.xml`. Both backups were created; both outputs parse as XML; permission-node counts and exception package names were preserved.
- WVKPROV duplicate-prefix repair applied to System `system_ext_property_contexts`; Vendor `vendor_wvkprov_prop`, BSD read allow and service binary were verified and left untouched. Post-audit: zero duplicate/conflicting prefixes and zero parse errors.
- Vendor LP extraction: PASS. Stock FUS System partition is 4,282,175,488 bytes; rebuilt image is 274,448,384 bytes larger. The `main` LP group has 589,725,696 bytes of reported headroom, but resize permission is **not established** and this is not proof of the live phone's active LP metadata.
- The build is a verified host image build, not a boot test. No flashing was performed. `boot_compatibility` and `flash_readiness` remain NOT_ASSESSED.


### VINTF audit CLI regression and recovery

The first matrix-aware audit attempt (`47400445938`) exposed a CLI-only path-type bug: `compare()` accepted string paths, while the new SDK reader expected `pathlib.Path`. The failure occurred before matrix results were generated; it was not a device-compatibility finding. Fixed by normalizing both roots at the API boundary (commit `0833adbc5565abc1cb002539fb2dc0624b6a6b53`) and adding a string-path regression test. The audit workflow now defaults to repaired System image run `47398086048`; the replacement exact-pair audit is pending.


### Latest CI after VINTF CLI fix — run 47401699013

A31 GSI Port Engine validation completed PASS. The job ran 320 unit tests, plus additional 14-test and 26-test suites, all without failures; pinned actionlint, OTA extractor verification, system_ext merge CLI, real 7z extraction, AOSP dynamic-super round-trip (both slots), EROFS LZ4/LZ4HC build/extract, filesystem inspector and analyzer CLI smoke tests also passed. The dedicated VINTF comparison tests passed in run `47401671949`.


The pair-assessment report now derives the required VNDK APEX name from the actual Vendor `ro.vndk.version`. When the matching APEX is present, it records that as positive evidence and narrows the remaining review to payload contents, linker namespace paths and ELF dependency/symbol resolution; it does not mark the ABI compatible. A regression test covers this distinction.


### Exact SM-A315F / SDK 37 forensic pair result — run 47409709942

The exact-pair audit completed its full read-only execution and uploaded artifact `a31-a315f-stock-vendor-audit-oneui95-a315f-stock`. The workflow conclusion is **failure by compatibility gate**, not a failed audit execution: image verification, LP parsing, VINTF parsing, property bridge and targeted evidence collection completed. The failure is intentional fail-closed behavior for unresolved compatibility blockers.

- Pair identity is exact SM-A315F, Vendor fingerprint `samsung/a31xx/a31:12/SP1A.210812.016/A315FXXS5DXB1:user/release-keys`, kernel baseline 4.14.186, System SDK 37 and Vendor VNDK 31. No A315G donor was substituted.
- The rebuilt System image is 4,556,623,872 bytes. The stock FUS logical System limit is 4,282,175,488 bytes, so this run reports `BLOCKED_OVERSIZE` by 274,448,384 bytes. The stock `main` group has a theoretical aligned resize candidate of 4,557,111,296 bytes and 314,789,888 bytes remaining afterward. This is only stock-FUS geometry; it is not the live phone's resized layout. This run did not receive the operator capacity override, so it does not evaluate the user's estimated 5.9–6.2 GB System capacity. No flash-readiness conclusion follows.
- Split SELinux CIL compiles on the host at fallback policy version 31, equal to the A31 maximum 31. The exact device FCM/policy version is absent, so the report is `PASS_ASSUMED_VERSION`, not an unconditional device-policy pass.
- The static VINTF comparator found one required framework-matrix HAL unmatched in the device/vendor manifest: `com.google.android.moseyservice / IMoseyService / default`, sourced from `system/product/etc/vintf/compatibility_matrix.xml`. A similarly named entry in the GSI framework manifest (`system/system_ext/etc/vintf/manifest/manifest_mosey.xml`) is not proof that the device manifest provides the service: AOSP defines the framework matrix as requirements on the device manifest, while the framework manifest describes services provided by the framework. Do not fabricate a vendor HAL declaration or service binary. The exact vendor-side implementation must be found, or the product FCM requirement must be traced to its owning product module and proven unnecessary before any removal.
- The Codec2 `default0` manifest candidate remains review-only. The A315F Vendor has a MediaTek HIDL 1.2 component-store service, while the additional Samsung software service has its own init rc. No evidence yet proves that the extra `default0` declaration is orphaned; retain it until the service/client relationship is resolved.
- The VNDK 31 APEX is present, but its payload, linker namespace visibility and every Vendor ELF dependency/symbol resolution are not yet validated. SDK 37 versus VNDK 31 alone is not a compatibility verdict.
- The exact GSI contains 37 eBPF ELF objects. The BPF inventory includes newer program-section families such as `tp_btf`, `raw_tp`, `iter`, `fuse`, `sockops`, `connect4/6`, `sendmsg4/6` and `sched_cls`, with BTF/BTF.ext metadata. The A31 defconfig's baseline BPF/netfilter flags are positive but insufficient to establish support for these program types. No verifier execution was performed.
- The Tethering APEX itself contains `/bin/netbpfload`; its absence from `/system/bin` is expected because `system/etc/init/netbpfload.rc` and `netd.rc` arrange APEX service override. Do not treat the missing System-bin path as a missing loader. However, AOSP Connectivity's 25Q2+ loader requires kernel 5.4, and the A315F 4.14.186 kernel is below that hard gate. Android V+ also documents additional minimum patch levels for supported LTS branches; 4.14 is not among the accepted V+ branches. This is a System-to-kernel compatibility blocker, not something a System-only file replacement can solve.
- The GSI's `netd.rc` requests `BPF` and `PERFMON` capabilities. Linux introduced `CAP_BPF` and `CAP_PERFMON` in 5.8. Their use against a 4.14 kernel is a separate high-risk service-start/privilege compatibility issue; do not simply delete these capabilities or replace them with `SYS_ADMIN` without proving the exact service behavior and security policy.
- The `epoll_pwait2` scan found no undefined imports among 4,298 native ELF files. This removes one obvious dynamic-linker import concern, but does not prove that every code path avoids the syscall on a 4.14 kernel. The libc and Tethering APEX payloads export the symbol; runtime syscall behavior still needs a controlled test.
- Three vendor group names remain unresolved in `platform.xml`: `vendor_flush_group`, `vendor_dsms` and `vendor_secdir`. Do not invent numeric GIDs.
- The audit made zero automatic compatibility mutations. The host secilc run is not a boot test. No image was flashed; boot compatibility and flash readiness remain `NOT_ASSESSED`.

Artifact contents include the exact Vendor image, VINTF comparison, pair assessment, targeted compatibility evidence, System/Vendor tree audits, capacity report, SELinux compile report and forensic summary. Use the artifact from [workflow run 47409709942](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47409709942) for line-by-line re-analysis.



### Corrected A31 kernel evidence and VNDK 32 interpretation — 2026-12-04

The earlier audit's hard-coded `4.14.186` kernel value was wrong for the A31 profile and has been removed from the audit workflow. The user clarified the relevant distinction:

- **A31:** OpenWrt kernel tree `4.14.357` with a reported BPF `5.15` backport. The A31 Android boot/runtime has not been tested with this kernel.
- **A41:** separate device, kernel `4.14.186` with BPF `5.4`. Do not use this as the A31 kernel baseline.
- The audit now records the A31 kernel base, reported BPF backport, evidence level and test status separately. The backport is marked operator-supplied/unverified and OpenWrt-only until the exact Android kernel source/config/patches or a device test proves it. A 4.14 base version alone must not be used to declare the BPF stack unsupported; equally, a BPF 5.15 backport does not prove the entire Android 17 BPF object set loads. Verify each object against the actual Android kernel verifier.
- `epoll_pwait2` syscall support remains a separate check. A BPF backport does not imply Linux syscall 441 was backported.

The audit now inventories all versioned VNDK APEX filenames. The exact A315F Vendor reports `ro.vndk.version=31`; the matching `com.android.vndk.v31.apex` is present in the GSI. The GSI also contains `com.android.vndk.v32.apex`, but **VNDK 32 is not the matching runtime payload for this Vendor 31 image**. It is relevant when a Vendor declares VNDK 32; its presence does not replace or upgrade the required VNDK 31 payload. VNDK was deprecated for newly built Android 15+ devices, but legacy VNDK APEX versions remain relevant for older vendor images. The current audit records VNDK 32 presence as inventory evidence only; it does not claim its payload ABI has been validated.

### Mosey HAL: exact service contract and Vendor-only source requirement

The SDK 37 product matrix requires `com.google.android.moseyservice / IMoseyService / default`. A public Rust/AIDL source reference was found at `nhansp/vendor_google_mosey`. It implements the Pixel namespace `com.google.pixel.moseyservice/IMoseyService/default`, not the GSI's required Android namespace `com.google.android.moseyservice/IMoseyService/default`. Its AIDL method contract is useful, but its AWDL implementation still contains explicit TODO paths in capture/transmit/mDNS/netlink, and GitHub reports no repository license. It is not ready to copy into the A315F Vendor image or to call a finished implementation. The exact A315F Vendor inventory also has zero Mosey/Wonder/AWDL files. The public Samsung One UI 8.5 implementation guide is tested on Qualcomm SM-S9280 and requires proprietary `mosey_server`, `libmosey_daemon_ffi.so`, `MoseyApp.apk` and `wonder.ko` extracted from its matching Qualcomm firmware; those are not a valid MT6768 donor. The separate `thelok1s/mosey-extended` project registers a third, different interface `com.google.pixel.service.IService/default`.

No System files were changed for this correction. The Vendor-only source/namespace/implementation blocker and exact requirements are documented in [docs/mosey-hal-source-gap.md](docs/mosey-hal-source-gap.md). The next source integration must either obtain permission and finish/adapt the Pixel namespace implementation, or provide the actual SDK 37 Android-namespace AIDL contract and compatible implementation. A VINTF-only declaration or no-op Binder stub is not counted as a completed HAL.



### Vendor-only first-stage fstab patch — 2026-12-04

The user confirmed that Product is removed from the A31 target layout and asked that Vendor be the only partition modified. A dedicated workflow now rebuilds the authentic SM-A315F FUS Vendor ext4 image after deleting the exact `product /product` entry from `/etc/fstab.mt6768`. The patch script changes no other fstab line, AVB flag, mount option, encryption setting, System image, LP metadata or kernel. The output must pass ext4 verification and prove that the Vendor mount remains while no Product mount remains. This is a Vendor-image filesystem patch, not a boot test.

The audit gate now treats System image capacity as informational only, per operator direction. It still reports the stock FUS capacity evidence and keeps `flash_ready=false`; capacity no longer blocks the Vendor compatibility CI gate. The actual device logical System size is not being certified in this workflow.


### Patched A315F Vendor artifact — run 47416037896

The Vendor-only fstab patch completed successfully against the SHA-256-verified Samsung SM-A315F FUS Vendor source (`A315FXXS5DXB1`).

- Output: `vendor-patched.img`, 770,576,384 bytes.
- SHA-256: `21bba224a0bed96365a0f073246084c3c1809b44c830d14651ea64f7a99034e2`.
- Removed exactly one entry: `product /product ... logical,first_stage_mount` from `/etc/fstab.mt6768`.
- Verified the `vendor /vendor ... logical,first_stage_mount` entry remains and no `/product` mount remains in the patched fstab.
- ext4 consistency check completed successfully.
- Preserved the Vendor's `plat_sepolicy_vers=31.0`, `ro.vndk.version=31`, fingerprint and all non-fstab payload files.
- This artifact does not add Mosey or Wonder files and is not a device boot test.

Download the artifact from [Vendor patch workflow run 47416037896](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47416037896). The exact-pair audit workflow is being redirected to consume this patched Vendor artifact while retaining the original FUS provenance and LP metadata as reference.



### Final Vendor-only image: Product removed + Mosey VINTF declaration — run 47417384476

The final Vendor artifact was rebuilt from the SHA-256-verified A315F FUS Vendor. It contains two deliberate Vendor-only changes:

1. Removed the single `product /product` first-stage mount entry from `/etc/fstab.mt6768`. The Vendor mount remains at line 11; no Product mount remains.
2. Added `/etc/vintf/manifest/manifest_mosey.xml` declaring the exact SDK 37 device-side AIDL requirement `com.google.android.moseyservice / IMoseyService / default`. The file has SELinux label `u:object_r:vendor_configs_file:s0`.

Final image:
- File: `vendor-mosey-vintf.img`
- Size: 770,531,328 bytes
- SHA-256: `12ef4c94bbb3a382186124a0f3559847d74dbd2802add42d1e7e2caef07845bf`
- ext4 consistency check: PASS.
- No System payload, kernel, LP metadata, Vendor properties, VNDK value or existing Vendor SELinux policy was changed.

**Mosey limitation:** this is a VINTF declaration-only boot-compatibility stub. The Vendor image still does not contain `mosey_server`, `libmosey_daemon_ffi.so`, or a Binder runtime implementation. The static VINTF matrix can now see the required declaration, but runtime service registration and AirDrop functionality are not provided. The targeted evidence tool now reports this distinction explicitly as `VINTF_DECLARED_RUNTIME_SERVICE_MISSING`; no fake runtime success is claimed.

Artifacts:
- [Final Vendor image workflow run 47417384476](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47417384476)
- [Small verification report artifact](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47417384476)

The exact-pair audit against this final Vendor image is running as [run 47417535375](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47417535375).


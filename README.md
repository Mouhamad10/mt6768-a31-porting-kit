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

GitHub Actions run #47299303600 completed with an EROFS `system.img` using LZ4HC level 12 (4,556,623,872 bytes; SHA-256 `aa7770b32064c8f9afe2478fff791ff8287571faa1416d8e002711712b941409`). `fsck.erofs` and tree-metadata verification passed. The cross-tree property-context audit now reports 2,209 rules, zero parse errors and zero duplicate/conflicting prefixes. VINTF static inventory is complete (648 system entries, 107 vendor entries, 35 shared, 69 vendor-only) with zero XML parse errors. The output is not marked flash-ready because the exact A31 system partition capacity is still unverified, and no physical-device boot test has been run.

The Lumi EROFS release labelled SM-A315F still exposes A315G vendor/ODM DLKM fingerprints. Keep that cross-variant risk explicit; do not assume the release label alone proves A315F modem/HAL equivalence. The VINTF comparator was also narrowed to actual `etc/vintf` XML so unrelated Samsung configuration XML no longer creates false parse failures.

The EXT4 Lumi release is treated as an A315G-fingerprint donor, not as a proven A315F target vendor. Its workflow defaults to audit-only; an explicit manual dispatch must both enable donor editing and acknowledge the cross-variant risk. The separate A315F-labelled EROFS release is also fingerprint-checked before it is used as the system-policy reference.

The public A31 kernel source baseline `A315FXXS5DXB1` declares `POLICYDB_VERSION_MAX=31` and `POLICYDB_VERSION_XPERMS_IOCTL=30` in `security/selinux/include/security.h`. The One UI GSI's FCM `kernel-sepolicy-version` must therefore be no greater than 31 for this kernel baseline. The split-CIL compile audit is being run against the exact GSI/vendor pair; host compilation and target-kernel policy loadability are tracked separately.


## One UI 9.5 / Android 17 A31 port — verified state (2026-12-04)

This section records the actual latest GitHub Actions output, not an aspirational checklist. The
port target is **SM-A315F / MT6768 / Linux 4.14.186**. The Lumi vendor image used by the current
workflow is fingerprinted internally as **SM-A315G**, so it is a donor with a cross-variant risk,
not proof of an A315F-equivalent vendor.

### Exact source and output provenance

| Item | Verified value |
|---|---|
| System intake URL | Pixeldrain file ID `TsrGCVBL` (the workflow's default URL) |
| Downloaded intake SHA-256 | `5597c5ee62415174ea223dcb6e7ff7cd050eec917e03bbb2637bce01e1d67031` |
| Selected archive member | `system.img` |
| Normalized input filesystem | EXT4 |
| Normalized system image SHA-256 | `1cd493bd43fedaa7932c7d9b6825e90b28752049c9040d1a494f3687c1661a39` |
| Android SDK | `37` (`ro.build.version.sdk=37`) |
| One UI version property | `ro.build.version.oneui=90500` (One UI 9.5) |
| Incremental build | `S948BXXU6ZZKN` |
| Namespaced build fingerprint | `samsung/m3qxxx/qssi_64:17/CP4A.261205.008/S948BXXU6ZZKN:user/release-keys` (`ro.system.build.fingerprint` and `ro.product.build.fingerprint`) |
| Security patch property | `2026-11-05` |
| Observed system/product model properties | `ro.product.system.model=SM-S948B`; `ro.product.product.model=SM-S948B` |
| Output | EROFS `system.img` |
| EROFS encoder | LZ4HC level 12 |
| Output size | 4,556,623,872 bytes |
| Output SHA-256 | `1bdf4799b525c9954b3c3872fe5b517d3657f69ec22e93c5ed1b9b440347adfe` |
| EROFS fsck | PASS |
| Re-extracted content/metadata comparison | PASS: 8,147 expected entries, 8,147 actual, no missing/extra/changed entries; hard-link groups matched |
| Exact A31 system logical-partition capacity | NOT ASSESSED (no verified byte limit supplied) |
| Physical A31 boot test | NOT PERFORMED |

The source identity is now positively confirmed from the extracted properties: `ro.build.version.oneui=90500`, SDK 37, incremental `S948BXXU6ZZKN`, and the namespaced Samsung fingerprint shown above. The unnamespaced `ro.build.fingerprint` key itself is absent; the system and product namespaced fingerprints are present and agree. This is a Samsung SM-S948B/qssi_64 donor system, not an A31-built system image. Keep the intake hashes above attached to every report and artifact reference.

**Actions run:** [System port run #43](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47363714599)
and [Lumi/vendor bridge run #22](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47363714563).
The vendor bridge artifact is an independent audit of the same normalized system input; it is not
the patched system output.

### Repairs actually applied to the system tree

There are two verified system-tree changes in the latest system run:

1. **Display density:** `ro.sf.lcd_density=420` was applied to
   `system/build.prop`. The workflow verifies the value again after rebuilding and read-only
   mounting the EROFS output.
2. **Widevine key-provisioning property-context collision:** the exact prefix
   `init.svc.vendor.wvkprov_server_hal` was defined in both system_ext and vendor with
   incompatible SELinux types:
   - System: `u:object_r:wvkprov_prop:s0`
   - Vendor: `u:object_r:vendor_wvkprov_prop:s0`

   The vendor CIL declares `vendor_wvkprov_prop` and contains the required vendor-side read
   allowance; the vendor init tree declares the matching service. The guarded transaction removed
   only the duplicate system_ext property-context line at the validated path
   `system/system_ext/etc/selinux/system_ext_property_contexts`. The vendor rule, vendor CIL,
   service and binaries were not changed. The transaction recorded the original file hash and a
   rollback backup. Post-repair audit: 2,209 rules, zero duplicate prefixes, zero conflicting
   prefixes, zero duplicate exact keys and zero parse errors.

The property-context repair is narrow and hash/path guarded; it is not a blanket SELinux policy
relaxation. The system tree's final report lists the density property change; the separate
property-context transaction report records the second change.

### What the 20 compatibility stages did — exact boundary

The 20-stage engine is currently a **mixed inventory/audit engine with one safe property edit**,
not a 20-step autonomous ROM repairer. In the latest run:

- Stage 1 (`1-base-properties`): `applied` — density 420 in one system build.prop.
- Stages 2–4: `needs-review` — BPF/network, APEX, and framework/HAL candidates only.
- Stage 5: `audit`.
- Stage 6: `needs-review` — property consistency.
- Stage 7: `needs-review` — init/services.
- Stage 8: `needs-review` — filesystem metadata.
- Stage 9: `needs-review` — overlays/packages.
- Stage 10: `needs-review` — VINTF inventory.
- Stage 11: `needs-review` — package permissions.
- Stage 12: `not-applicable` — firmware/modules.
- Stage 13: `needs-review` — UI assets.
- Stage 14: `needs-review` — duplicate library basenames/SONAME candidates.
- Stage 15: `audit` — configuration surface.
- Stage 16: `needs-review` — partition layout.
- Stage 17: `needs-review` — SELinux file contexts.
- Stage 18: `not-applicable` — linker config in the engine's stage model.
- Stage 19: `needs-review` — init triggers/imports.
- Stage 20: `needs-review` — XML well-formedness.

The separately executed property-context transaction is the second system change; it is not one of
those 20 stage results. No APEX, HAL library, VINTF manifest, init service, linker namespace,
filesystem ownership, file_contexts or BPF binary was changed by those stages.

### Lumi vendor findings and why it was not modified

The pair assessment reports:

- Target profile: SM-A315F, kernel 4.14.186.
- Vendor fingerprint: `samsung/a31nsxx/a31:12/SP1A.210812.016/A315GXXU5DXJ1:user/release-keys`.
- Detected vendor variant: **A315G**; target/vendor variant mismatch: **true**.
- System SDK 37 versus vendor VNDK 31 (gap 6): high-priority review signal, not by itself proof of failure.
- Vendor platform sepolicy version 31.0; system mapping `31.0.cil` is present.
- VNDK v31 APEX is present.
- 50 APEX packages were inventoried, including compressed Google APEX payloads.
- Two logical fstab entries (/vendor and /product) need exact target super/Lp metadata before any mount-topology decision.
- One C2 `default0` manifest candidate needs matching init/service/client evidence before removal.
- Three vendor-prefixed platform.xml group names were flagged for validation; the current scanner does not prove they are invalid.
- 8 review candidates; no vendor mutation was justified.

The independent vendor bridge run used the same normalized system input SHA-256
`1cd493bd43fedaa7932c7d9b6825e90b28752049c9040d1a494f3687c1661a39`. It reported zero vendor
mutations and restored the exact original EXT4 vendor image. Input and output vendor SHA-256 were
both `5b04a1d931a461ed946fa07e6f7aef771f127253b629ce499dfe92883b267ef0`. This is intentional:
the source's A315G identity makes blind A315F binary-offset, HAL, modem, fstab or VINTF changes
unsafe. A successful audit workflow means the audit completed; it does not mean the vendor is
compatible or repaired.

### Cross-tree static results

- System ELF inventory: 2,160 ELF files; 494 SONAME groups.
- Vendor ELF inventory: 1,299 ELF files; 435 SONAME groups.
- The duplicate/basename/SONAME findings are leads, not automatic grounds to delete or replace
  libraries. No library was copied or patched.
- VINTF inventory parsed 648 system entries and 107 vendor entries, with 35 shared keys and
  69 vendor-only keys; zero XML parse errors. The comparator is not a full
  `checkvintf` compatibility verdict and does not prove runtime HAL registration.
- The cross-tree property-context audit after the targeted repair found no exact duplicate keys
  or conflicting prefixes. The 610 prefix/exact overlaps remain explicitly classified as
  candidates, not proven collisions.
- The system audit recorded no ELF parse errors. The output metadata comparison is exact for the
  fields it records, but does not validate Android boot behavior.

### Split SELinux policy compile gate — active investigation

The system workflow runs `tools/sepolicy_compile_audit.py` against the extracted system/vendor
split CIL before EROFS rebuild. It prefers the exact VINTF
`kernel-sepolicy-version`; if the source pair does not provide one, it compiles at the explicitly
labelled fallback version 31. The A31 4.14.186 source baseline declares
`POLICYDB_VERSION_MAX=31`. A fallback result is diagnostic
(`PASS_ASSUMED_POLICY_VERSION`), not an exact FCM pass.

**First real compile attempt (run #45) did not reach a policy verdict.** Ubuntu 24.04 supplied
`secilc 3.5`, which rejected the Android 17 CIL construct `permissionx ... (nlmsg ...)` at
`plat_sepolicy.cil:16415` with `Unknown permissionx kind, nlmsg`. This is a host-compiler
language-version limitation, not proof that the A31 kernel rejects the policy. The run correctly
blocked the image rebuild and uploaded the failure report; no new `system.img` was produced by
that run.

The workflow now builds a pinned **SELinux userspace 3.11** `libsepol` + `secilc` from official
release source archives (SHA-256 verified before build), then uses that compiler for the same
policy-version-31 compile. The pinned source digests are `libsepol-3.11.tar.gz` =
`79f3d2c88f44b7eb5cf54d9792e03232297e17f97a179163f2750099a00f164d` and
`secilc-3.11.tar.gz` =
`1fb7de005d35ae0ac6ff8f8fc955d08a15b5c1a67e961b97ef987576af0db11a`. This version includes the `nlmsg` CIL syntax. The AOSP policy change
introducing `nlmsg` explicitly retains the legacy netlink permissions for kernels below 6.13 and
uses the new extended-permission rules for kernels 6.13 and later; therefore the presence of
`nlmsg` syntax alone must not be treated as an automatic 4.14 blocker. A successful host compile
still does **not** prove that the resulting policy can be loaded by this exact A31 kernel. The
workflow records `sepolicy-compile-report.json`; compile failure, missing required input, timeout,
or policy version above 31 blocks the image build. The first run using the pinned 3.11 compiler
must complete before this gate can be called validated.

### Remaining blockers — do not paper over them

1. **A315G vendor vs A315F target:** obtain and fingerprint a true A315F vendor/ODM/modem set, or
   establish component-by-component equivalence. Do not port A315G binary offsets based only on
   model labels or old ColorOS notes.
2. **Android 17 / kernel 4.14 compatibility — epoll_pwait2:** Linux added the
   `epoll_pwait2` syscall in 5.11 (AArch64 syscall 441); the A31 4.14.186 kernel predates it.
   The current AOSP Bionic wrapper forwards to `__epoll_pwait2`; its own test explicitly treats
   `ENOSYS` as “no epoll_pwait2 in this kernel”. That proves the wrapper does not itself guarantee
   a fallback, but it does not prove which framework callers require one.

   Exact One UI 9.5 donor artifacts flagged by the pair report:
   - `system/lib64/bootstrap/libc.so`: SHA-256
     `5f09fb8ba3cb6ef63d169b93b940c553e0fcf6e8279527198503aeeeee6b1eae`, build ID
     `59ce89f6adcb9f2a4cafa755bf20e423`.
   - `system/lib64/bootstrap/hwasan/libc.so`: SHA-256
     `92cd02d406df6e4376327b360ab894d4cf7d21486261ac21e4fb7013fe9e2fcf`, build ID
     `72428a3ec71c34e827ec9e828249ad8f`.
   - `system/lib/bootstrap/libc.so`: SHA-256
     `c2f3e3651d494e8d9ec2172fe0770fa89097a824bb22159e3e2489761a3a1ffe`, build ID
     `68029e934fc39ca8db6fe99aab22260e`.

   The report only confirms the symbol text; it does not yet contain the function disassembly,
   call-site evidence, or runtime ENOSYS behavior. A historical ColorOS17 patch offset
   (`0x109400`) belongs to a different binary and must **not** be copied to these builds. Next
   safe step is symbol-boundary disassembly and call-site analysis for these exact hashes, then
   a build-ID/hash-guarded fallback patch with timeout/signal-mask tests if the function body and
   ABI support it. This project stage intentionally does not modify the kernel.
3. **Compressed APEX:** inspect payload manifests, versions, signatures, embedded ELF dependencies
   and apexd activation requirements before replacing or unpacking any APEX.
4. **VINTF/C2:** inspect the exact C2 service RC, manifest fragments, codec clients and device
   matrix. Do not remove `default0` based solely on a historical ColorOS17 patch.
5. **fstab / dynamic partitions:** obtain the exact SM-A315F `super.img` LP metadata and partition
   sizes before changing logical mount entries or claiming flash fit.
6. **Platform groups:** resolve `vendor_flush_group`, `vendor_dsms` and `vendor_secdir` against
   the exact target vendor group/AID definitions before editing platform.xml.
7. **Runtime validation:** no split-policy load on the A31 kernel, HAL registration, linker
   namespace runtime test, SELinux denial capture, or physical boot test has been performed.
8. **Capacity:** the rebuilt EROFS image is 4,556,623,872 bytes, but the exact system logical
   partition capacity is unknown. It is not flash-ready.

Do not convert a `needs-review` item into a patch without a specific source path, exact
precondition/hash, compatible target/vendor evidence, a reversible transaction, and a
postcondition test. A build artifact is not a bootable-ROM certification.


### Workflow intake correction (2026-12-04)

The first rerun after adding the SELinux compile gate stopped before GSI extraction: the
cross-repository Lumi release-asset request received HTTP 403. A direct public
`browser_download_url` was also intermittently rejected with HTTP 403, so that workaround was
not retained. The system workflow now downloads the already verified Lumi EROFS artifact from
this same repository (run `47299808771`), then checks the exact 457,768,960-byte size and pinned
SHA-256 `b9957bf18f2978da8009b7a3d8f20e578eadf72a832fb863fe85af75e6f3c34d` before extraction.
This removes the cross-repository dependency without relaxing source integrity checks. The first
full run with this same-repository source and the corrected SELinux 3.11 build is pending.


SELinux references used for this gate: [SELinuxProject 3.11 release](https://github.com/SELinuxProject/selinux/releases/tag/3.11),
[CIL permissionx syntax](https://github.com/SELinuxProject/selinux/blob/main/secilc/docs/cil_class_and_permission_statements.md),
and [AOSP netlink xperm compatibility change](https://android.googlesource.com/platform/system/sepolicy/+/dd25127cc939a280a70091701691141a9aab584d).


Additional epoll references: [Linux man-pages — epoll_pwait2 introduced in Linux 5.11](https://man7.org/linux/man-pages/man2/epoll_wait.2.html),
[AOSP Bionic sys_epoll.cpp](https://android.googlesource.com/platform/bionic/+/master/libc/bionic/sys_epoll.cpp),
and [AOSP epoll_pwait2 ENOSYS test](https://android.googlesource.com/platform/bionic/+/master/tests/sys_epoll_test.cpp).

### CI follow-up — pinned SELinux compiler failure isolated (2026-12-04)

- Run #49 (`47371665595`) completed intake, extracted the GSI, applied the density recipe and the hash-gated WVKProv property-context repair, and completed static System/Vendor audits. It then failed downloading SELinux 3.11 sources because that workflow revision used release tag `3.10` with 3.11 asset names (HTTP 404). No image rebuild occurred.
- Run #50 (`47371697381`) stopped earlier because the public Lumi donor browser-download URL returned HTTP 403 after retries. The GSI and policy compiler steps were skipped.
- Run #51 (`47372321373`) successfully downloaded and hash-verified both official SELinux 3.11 source archives and built `libsepol.a`. It then failed during Makefile discovery: the wildcard `*/secilc*/Makefile` selected `secilc/docs/Makefile`, so make ran in the documentation directory and reported `No rule to make target 'secilc'`. This was a workflow path-selection bug, not a source, compiler, or policy incompatibility.
- Workflow correction committed as `7f2b46137d3cfb73e7b6d04184fa29e500a0ba48`: discovery now matches only `*/secilc/Makefile`, excluding the nested docs Makefile. The step label was corrected too: the pinned Lumi donor is not an exact A315F vendor. Its assessment fingerprint reports variant A315G while the System target is A315F; the mismatch remains a review item, not silently reconciled.
- Run #51 did not reach `secilc` linking, split-policy compilation, EROFS rebuild, or image verification. The Makefile-selection correction requires a fresh CI run. Do not call the SELinux gate validated until that run builds and executes the 3.11 compiler and its policy report is inspected.

The 3.11 source archive digests were confirmed against official SELinuxProject 3.11 release metadata: `libsepol-3.11.tar.gz` SHA-256 `79f3d2c88f44b7eb5cf54d9792e03232297e17f97a179163f2750099a00f164d`, and `secilc-3.11.tar.gz` SHA-256 `1fb7de005d35ae0ac6ff8f8fc955d08a15b5c1a67e961b97ef987576af0db11a`.

### SELinux 3.11 build follow-up and strict donor-variant guard (2026-12-04)

- Run #54 (`47374147230`) proved the same-repository artifact transport works: the 457,768,960-byte vendor image was downloaded, size-checked, and SHA-256 verified; the GSI was normalized, the A31 system recipe and compatibility audit ran, and read-only System/Vendor audits completed. The run then failed while compiling the pinned SELinux 3.11 `secilc`: `secilc.c` includes `<sepol/cil/cil.h>`, but the source archive keeps that public header under `libsepol/cil/include/cil/` until the upstream `libsepol/include` install target stages it. The static `libsepol.a` build itself succeeded. No split-policy compile or new `system.img` was produced by #54.
- Compiler correction committed as `c9c3cb60ed54f3252d125a17c3772071ae8047c4`: the workflow now runs the upstream `libsepol/include` install target into a private staging directory, verifies `stage/usr/include/sepol/cil/cil.h`, and builds `secilc` against those staged public headers plus the pinned static library. This avoids modifying the runner's system include tree. CI validation is pending.
- The downloaded donor is **not an SM-A315F vendor**. The pair assessment identifies `samsung/a31nsxx/a31:12/.../A315GXXU5DXJ1:user/release-keys`, `variant_detected=A315G`, while the target is SM-A315F. It also reports System SDK 37 versus Vendor VNDK 31 (gap 6, review-only). The donor name in the artifact is not evidence of its actual model.
- Independent audit run #82 (`47373798759`) completed its static audits and host SELinux compile, but correctly ended `AUDIT_COMPLETE_WITH_COMPATIBILITY_BLOCKERS`; `compatibility_gate_passed=false` because of the cross-variant vendor. Its SELinux result was `PASS_ASSUMED_VERSION`, not an exact FCM pass: policy version 31 was assumed from the A31 4.14.186 baseline because the exact FCM kernel policy version was absent. The compile output is diagnostic only and does not prove policy load or boot.
- A second safety correction committed as `bd37842ef21e95652344becbe89c9a8b35cc5276`: the system workflow now assesses the donor variant before any vendor-dependent mutation. The WVKProv property-context repair and split-policy compile run only when the donor is positively identified as the exact SM-A315F target. For a mismatch/unknown variant, both are skipped; the system-only candidate may still be rebuilt, but `intake-status.json` records `BLOCKED_VENDOR_VARIANT_MISMATCH` and `system_only_candidate_vendor_variant_mismatch`. This prevents applying the A315G-derived property-context decision to an A315F target.
- Run #56 (`47375417559`) is the first CI execution containing the donor-variant guard and the staged-header compiler correction. Its outcome must be checked before counting either change as validated.

### Variant-guard validation result (2026-12-04)

- Run #56 (`47375417559`) successfully downloaded the same-repository donor artifact and GSI, normalized the System image, ran the A31 recipe and compatibility engine, and correctly detected `target=A315F`, `donor=A315G`, `variant_mismatch=true`. The WVKProv repair was skipped as intended, and the read-only audit explicitly reported that the collision remained rather than silently claiming it was fixed.
- The run then exposed a conditional-path bug in the audit step: it unconditionally `chown`ed `property-context-repair.json` even though the guarded repair was intentionally skipped and therefore had not created that report. This was the only reported failure at that point; the SELinux compiler build and image repack were not reached.
- Fixed in commit `fad9941f073fb38253e68cda9a6a1af68e8cd863`: the audit step now changes ownership of `property-context-repair.json` only when the file exists. The transaction report remains independently guarded. A new CI run is required to validate this path and continue to the pinned compiler build.
- The remaining WVKProv property-context collision is deliberately unresolved for this A315F target because the available donor is A315G. Do not remove the system definition using this donor until an exact A315F vendor proves the corresponding vendor context and policy are authoritative.

### Authentic SM-A315F stock vendor recovered from Samsung FUS (2026-12-04)

- Samsung FUS history for model `SM-A315F`, region `ILP`, explicitly lists the project base build `A315FXXS5DXB1/A315FOJM5DXB1/A315FXXS5DXB1/A315FXXS5DXB1`. The pinned SamLoader 2.2.0 client downloaded that exact version; the AP `.tar.md5` passed SamLoader MD5 verification. No IMEI or serial number was used, and no flashing was performed.
- Successful source run #4: `47376784191`. Artifact `a31-a315f-stock-vendor` ID `15862886265` contains the extracted stock `vendor.img` and provenance. Vendor image: ext4, 793,567,232 bytes, SHA-256 `c0d3aabef74ae2d0562e172e721dbe7961a3227804b38bee81d3d931d20060e6`. Fingerprint: `samsung/a31xx/a31:12/SP1A.210812.016/A315FXXS5DXB1:user/release-keys`. Source is the official Samsung FUS AP package `AP_A315FXXS5DXB1_CL25681560_QB76737892_REV00_user_low_ship_MULTI_CERT_meta_OS12.tar.md5`; vendor was extracted from `super.img.lz4` using LP metadata slot 0.
- The System workflow no longer uses the mislabeled A315G Lumi image as the target vendor. Commit `3ec15389ef5c69cb478505883eac9ca6b498c2b8` switched the workflow to resolve the latest unexpired `a31-a315f-stock-vendor` artifact, verify its firmware identity, image size and SHA-256, then mount the ext4 vendor read-only. Commit `a3df47e550e446120443dfde3fd22ccdd8f5195c` fixed the GitHub token expressions used by the artifact resolver. Run #60 (`47378564396`) has now passed exact-vendor artifact resolution and verification, GSI intake, the conditional compatibility engine, the A315F-only WVKProv repair, read-only boot-critical audits, pinned SELinux 3.11 compiler build, split-policy compilation against the A31 policy ceiling, and EROFS repack. At the latest check, the `Upload image only` step was still running; therefore its final artifact hash and final workflow conclusion are not yet verified.
- Run #57 (`47375983035`) is a **system-only diagnostic candidate**, not the final A315F pair: it was built with the A315G donor but the new guard correctly skipped the WVKProv mutation and split-policy compile. Its output EROFS image was 4,556,623,872 bytes, SHA-256 `3f595cccc9230fbf27923a21731d63ce9dddf82051e95eaf648d01540af640c7`; EROFS fsck and source/output metadata comparison passed. Target partition capacity was not supplied, and boot testing was not performed. Do not treat that artifact as the final A315F port.
- The pinned SELinux 3.11 source compiler now builds successfully in run #57. That run intentionally skipped split-policy compilation because the vendor was still A315G. The next exact A315F run will exercise the WVKProv gate and split-policy compile against the authentic A315F vendor.
- The firmware workflow was restored to the known-good revision that completed run #4; the independent workflow YAML validator passed after the restoration (run #2, `47378466550`).


### Exact A315F pair build #60 — verified image and repair evidence (2026-12-04)

Run [#60 / 47378564396](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47378564396)
completed successfully using the authentic Samsung FUS A315FXXS5DXB1 Vendor artifact and the
pinned One UI 9.5 / Android 17 System intake. This is the first System image build in this
workflow series whose Vendor variant was positively verified as **SM-A315F**, not A315G.

**Output image**
- Artifact: `a31-system-image`, ID `15863684897` (3,792,772,932-byte ZIP artifact).
- EROFS `system.img`: 4,556,623,872 bytes.
- Compression: LZ4HC level 12.
- SHA-256: `8d790297213d240a870713be435646f043c34bb63d0ddf415d98aa8d3efc5cf6`.
- `fsck.erofs`: PASS.
- Metadata verification: PASS; 8,147 expected and actual entries, zero missing/extra/changed,
  hard-link groups matched.
- `intake-status.json`: `vendor_pair_status=MATCH`, `vendor_variant_detected=A315F`,
  `post_build_verification=PASS`.
- **Not flash-ready yet:** exact stock System LP size is 4,282,175,488 bytes and this image is 274,448,384 bytes too large for the current partition. The stock `main` LP group has a theoretical aligned resize candidate, but live-device metadata has not been checked; no A31 kernel mount or physical boot test was run.

**Repairs actually applied to this image**
1. Density: `ro.sf.lcd_density=420` in the System top-level `system/build.prop` only.
2. WVKProv property-context collision: the exact A315F Vendor defines
   `init.svc.vendor.wvkprov_server_hal` as
   `u:object_r:vendor_wvkprov_prop:s0`, and its CIL declares
   `vendor_wvkprov_prop` with a read allow for `bsd_31_0`. The conflicting System
   `system_ext_property_contexts` prefix mapped the same key to
   `u:object_r:wvkprov_prop:s0`. The guarded transaction removed only that System
   duplicate (line 917); Vendor policy/context and the service binary were untouched.
   Before/after System file SHA-256:
   `e6aeba1154b45e7555d8e22f02789b579946f0bb370165908822a0a535e38f9c` →
   `260be5afa57cc7d39650fb77bda8cdc4b5eced3775c03ce4207481e78b70ea57`.
   A backup and rollback transaction were emitted. Post-audit: no duplicate/conflicting
   property-context keys and zero parse errors.
3. SELinux split-policy diagnostic compile: pinned SELinuxProject `secilc 3.11`
   compiled System + exact A315F Vendor CIL successfully (`returncode=0`, output
   2,068,981 bytes) at policy version 31, within the A31 kernel's maximum 31.
   Status is deliberately `PASS_ASSUMED_POLICY_VERSION`: the exact FCM policy version
   was not found and 31 was supplied as an explicit target-kernel fallback. This is
   host compile evidence, not proof that the device kernel will load the policy.

**Exact pair findings after the repair**
- System SDK 37; A315F Vendor VNDK 31; gap 6 is classified review-only. The System
  contains the VNDK v31 APEX; this removes one missing-component concern but does not
  prove all runtime linker dependencies resolve.
- Property-context cross-tree audit: 2,209 rules, zero parse errors, zero duplicate
  exact keys, zero conflicting exact contexts, zero duplicate prefix keys and zero
  conflicting prefix contexts. The 610 prefix/exact overlaps are explicitly
  `overlap_candidate_not_proven_conflict`, not repair targets.
- VINTF static inventory: 648 System entries, 107 Vendor entries, 35 shared and
  69 Vendor-only; zero XML parse errors. Vendor-only entries are not automatically
  missing HALs and were not merged or deleted.
- System tree audit: 7,266 paths, 2,160 ELF files, 53 APEX, 285 APK, zero ELF/hash
  audit errors. Vendor tree audit: 2,588 paths, 1,299 ELF files, zero ELF/hash
  audit errors. Duplicate SONAMEs/basenames remain candidates, not proof of a broken
  runtime load.
- Pair assessor still flags Android 17 / Linux 4.14.186 syscall/BPF compatibility,
  three Vendor-prefixed platform GIDs, one C2 `default0` manifest candidate and
  logical Vendor/Product fstab mounts for further evidence. No changes were made to
  these because the current reports do not prove the exact safe correction.
- Vendor image remained read-only; no Vendor, Kernel, boot, modem, ODM-DLKM or firmware
  bytes were modified.

**Next validation gates**
1. Verify the live phone's LP metadata, active `system` block-device size and
   `main` group maximum before considering a System resize. The stock FUS metadata
   and group headroom are now recorded in the section below.
2. Audit run #96 (`47380918592`) completed against exact System run #60 and exact
   A315F Vendor. Static audit execution passed; the compatibility gate failed only
   because the System image exceeds the current partition. Its reports are retained.
3. Resolve only confirmed System-side blockers (including syscall 441/`epoll_pwait2`,
   BPF userspace objects, compressed APEX activation, vendor AID/GID mappings and
   linker namespace requirements) with exact file hashes/build IDs and regression
   tests. Do not patch by filename resemblance or transplant offsets from another ROM.
4. After exact capacity and static repair gates pass, test the image on the A31 and
   collect first-stage init, linker, SELinux and HAL registration logs. Until then,
   `NOT_BOOT_TESTED` and `NOT_FLASH_READY` remain the correct status.


### Exact A315F LP group capacity and System resize candidate (2026-12-04)

Firmware discovery run [#14 / 47381622264](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47381622264)
completed from Samsung FUS model `SM-A315F`, region `ILP`, build
`A315FXXS5DXB1`. Artifact `a31-a315f-stock-vendor` ID `15864216682`
contains `vendor/super-extraction-report.json` and the pinned stock Vendor image.
The report is from raw LP metadata copy 0 of the exact AP package; no phone IMEI or
serial was used and nothing was flashed.

**Verified stock LP metadata**
- Backing `super`: 6,794,772,480 bytes; LP alignment: 1,048,576 bytes.
- `main` group maximum: 6,790,578,176 bytes.
- Current partitions in `main`: system 4,282,175,488; vendor 793,567,232;
  product 1,120,759,808; odm 4,349,952 bytes.
- Current `main` allocation: 6,200,852,480 bytes.
- Theoretical group headroom: 589,725,696 bytes.
- The raw super backing-space upper bound is 593,920,000 bytes; this is not itself
  permission to resize.

**Run #60 image fit**
- EROFS image: 4,556,623,872 bytes; current stock System logical partition:
  4,282,175,488 bytes; current-partition oversize: 274,448,384 bytes.
- With 1 MiB alignment, a resize candidate is 4,557,111,296 bytes
  (growth 274,935,808 bytes).
- That candidate would leave 314,789,888 bytes of the stock `main` group maximum
  unused, so it fits the **stock firmware's theoretical group ceiling**.
- This does **not** certify the live phone's current metadata. The device may have
  been updated, resized or repartitioned. `lpdump` from the actual device, active
  logical partition size via `blockdev --getsize64`, metadata-slot identity, group
  maximum and alignment must all be checked before any resize or flash.
- The image remains `BLOCKED_OVERSIZE` for the current partition and
  `flash_ready=false`. No automatic LP resize, `super.img` repack or flash was
  performed.

Forensic audit run [#96 / 47380918592](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47380918592)
used the exact A315F System run #60 and exact A315F stock Vendor. Static audit execution
passed; the compatibility gate correctly failed because the image exceeds the current
System partition. Its uploaded report is artifact `a31-a315f-stock-vendor-audit-oneui95-a315f-stock`
ID `15865340080`. The follow-up code now reports the aligned resize candidate and
remaining group headroom separately, without turning that candidate into flash permission.

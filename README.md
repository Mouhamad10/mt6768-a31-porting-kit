# MT6768 / Galaxy A31 (SM-A315F) Porting Kit

A field guide and toolbox for **kernel and GSI porting** on the **MediaTek MT6768 (Helio P65)**,
targeting the **Samsung Galaxy A31 (SM-A315F)**. It collects the parts that are hard to find and
hard to re-derive: a **crash database** from real boots, a **data-safe test method**, the **A31
patch stack**, build configs, a growing **evidence-driven GSI porting engine**, and ready-to-use
**Magisk modules**.

Everything here was produced while bringing the device up on a One UI 8 (Android 16) port
(UN1CA) running on the **stock Android 12 vendor** (`A315FXXS5DXB1`). The guiding rule throughout:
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

New here? Read [docs/GETTING-STARTED.md](docs/GETTING-STARTED.md) — what the repo is, every feature, and exactly how to run the three GitHub Actions.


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

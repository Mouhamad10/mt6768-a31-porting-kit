# MT6768 / Galaxy A31 (SM-A315F) Kernel Porting Kit

A field guide and toolbox for bringing up custom kernels on the **MediaTek MT6768 (Helio P65)**,
targeting the **Samsung Galaxy A31 (SM-A315F)**. It collects the parts that are hard to find and
hard to re-derive: a **crash database** from real boots, a **data-safe test method**, the **A31
patch stack**, build configs and tools, ready-to-use **Magisk modules**, and the roadmap from the
working 4.14 kernel toward a **5.10 GKI** build.

Everything here was produced while bringing the device up on a One UI 8 (Android 16) port
(UN1CA) running on the **stock Android 12 vendor** (`A315FXXS5DXB1`). The guiding rule throughout:
**the kernel adapts to the stock vendor's 4.14 ABI — the vendor partition is never patched; vendor
tweaks are done with a Magisk overlay instead.** (One narrow exception: the
[GSI vendor fstab patcher](tools/patch_vendor_fstab.sh) flips a `nofail` flag on a partition
*you've already removed from the layout* — see [`crash-database.md#5`](bring-up/crash-database.md).
That's fixing a self-inflicted boot-blocker from the GSI pairing itself, not a stock-vendor
behavior change, so it doesn't fit the Magisk-overlay model the rest of this kit uses.)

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
| [`tools/`](tools/) | Boot-image (un)packer, DT-table tools, build scripts, merge helpers, [vendor fstab patcher](tools/patch_vendor_fstab.sh) + [sepolicy mapping checker](tools/check_sepolicy_mapping.py) |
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
2. [`bring-up/recovery-test-method.md`](bring-up/recovery-test-method.md) — **read this before flashing anything.**
   You test a new kernel by writing it to the **recovery** partition, which never touches `/data`.
3. [`bring-up/crash-database.md`](bring-up/crash-database.md) — every boot crash hit so far, its root cause, and the fix.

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

Dated entries for runs done *on the repo owner's behalf, using their vendor/GSI and their
authorization* - not every commit, just end-to-end tool runs worth a record of what was tested
and what the result actually was.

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


## 2026-12-05 — CI path coverage and GSI input provenance

- Corrected `.github/workflows/port-evidence-pipeline-tests.yml`: removed duplicate path filters and added the linker namespace auditor plus its regression test to both push and pull-request path filters.
- GitHub Actions run [47500479539](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47500479539) passed all five test groups, including linker namespace audit tests.
- Pull-request validation on this branch also passed: [A31 GSI Port Engine #47500564099](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47500564099), [Compatibility Engine #47500564088](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47500564088), [ELF audit #47500564117](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47500564117), and [Port Evidence Pipeline #47500564141](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47500564141). All completed successfully; the evidence pipeline executed all five test groups, including the linker namespace audit.
- Updated the manual GSI port workflow to calculate the downloaded source payload SHA-256 before normalization removes the original download, and include the checksum/provenance sidecars alongside the rebuilt image artifact.
- The source-checksum artifact change is committed but the GSI workflow is restricted to `main`; it has not yet been exercised by a workflow run from this feature branch. It must be validated on the next authorized main-branch run before being treated as runtime-verified.
- No image was downloaded or modified in this change; no device boot or flash validation is claimed.

## GSI Port Engine development log

### 2026-11-27 — permissive GSI intake foundation (MT6768 / Helio P65 / Galaxy A31 SM-A315F)

- Reworked the GSI Action to accept direct image and archive URLs and preserve the payload if normalization or filesystem recognition is not possible.
- Added an intake/normalization helper for ZIP, 7z (when available), XZ, gzip, LZ4, and Android sparse images.
- ZIP/7z member selection prefers a recognizable system image name; if none is found, it falls back to a candidate instead of blocking the run.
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

- Added `tools/gsi_extract.py`: selects a single system payload from ZIP/TAR/7z archives without expanding archive paths, and normalizes XZ/gzip/LZ4 and Android sparse payloads where the required tools exist.
- Produces `system.img` plus a JSON provenance report containing source/output SHA-256, selected archive member, transformations and filesystem hint. Raw unknown inputs are preserved rather than falsely classified.
- Added synthetic tests for safe ZIP-member handling and preservation of opaque payloads. Added F2FS recognition to the intake filesystem hint.
- The engine extracts/normalizes the image payload only; it does not yet unpack filesystem contents, modify ROM files, assess compatibility, or claim boot success. Tests and CI status remain pending actual workflow execution.

### 2026-11-27 — first diagnostic analyzer stage

- Added `tools/gsi_analyze.py`: read-only signature identification for Android sparse, ext4, EROFS, F2FS, XZ, gzip, LZ4, ZIP and TAR, archive listing where supported, SHA-256, candidate system image listing, and a JSON report explicitly marking compatibility and boot validation as unassessed.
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
- The current bounded extractor handles raw payloads, ZIP/TAR/7z-selected payloads, gzip/XZ, LZ4 and sparse conversion when tools are present. 7z member extraction is streamed through a size bound rather than expanding archive paths into the workspace.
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


### 2026-12-05 — GSI source-integrity hardening (feature branch)

- Routed ZIP/TAR/7z extraction and decompression through the bounded `tools/gsi_extract.py` implementation. 7z support was retained (streamed member extraction); archive paths are not expanded into the workspace.
- The workflow compares the downloaded-source SHA-256 against `extract-report.json`. ext4/EROFS enter the editable-tree path; F2FS and unknown/future filesystem signatures are accepted in byte-preserving passthrough mode rather than rejected. ZIP/TAR/7z support remains enabled; 7z members are streamed through the bounded extractor. The artifact carries `source.sha256`, `source-provenance.txt`, and `extract-report.json`.
- Added regression assertions that distinguish the complete downloaded archive hash from the selected image-member/output hash; added the GSI extractor test file and its implementation dependencies to the evidence-pipeline CI path filters and test commands.
- The source-provenance sidecar is preserved through packaging rather than overwritten with a reduced one-line record.
- **Validation:** PR Port Evidence Pipeline run [47501015181](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47501015181) completed successfully; all six test groups passed, including the new `test_gsi_extract.py` suite. Compatibility Engine run [47501015163](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47501015163) and ELF audit run [47501015197](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47501015197) also passed. The A31 GSI Port Engine validation run [47501015192](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47501015192) was still in progress at the time of this update. No real GSI image was downloaded or modified, and no A31 boot/flash result is claimed.


### 2026-12-05 — permissive GSI intake and Stage 3 APEX audit

- GSI acceptance is no longer gated on ext4/EROFS recognition. ext4 and EROFS remain editable; F2FS and unknown/future filesystems are accepted and published unchanged with a verified SHA-256 passthrough path.
- Retained 7z archive extraction. Added archive-member fallback for noncanonical vendor names: canonical system image names first, then image-like members, then the largest non-metadata member. Ambiguous duplicate members remain rejected.
- Added tests for noncanonical ZIP/TAR member names, nested `.tar.gz`, bzip2, F2FS and unknown-format preservation, and retained mocked 7z streaming extraction. Added Zstandard decompression support through the installed `zstd` utility.
- Completed compatibility stage 3 with `tools/apex_audit.py`: structural APEX/CAPEX inspection (manifest, payload, public key, CAPEX original_apex), container hashes, member metadata, and explicit signature/runtime limitations. No signed APEX payload is rewritten or replaced.
- Added APEX audit results to the GSI artifact and added both GSI intake and APEX audit suites to Port Evidence CI.
- Rewrote `docs/06-gsi-porting.md` to remove the former ext4/EROFS-only acceptance claim and document passthrough semantics, 7z retention, provenance, and stage 3.
- Validation passed: Port Evidence Pipeline [47502249813](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47502249813) (including extractor, APEX/CAPEX, and GSI workflow YAML/shell syntax suites); Compatibility Engine [47502249742](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47502249742) (20-stage engine including stage-3 APEX integration); A31 GSI Port Engine validation [47502249702](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47502249702); and ELF audit [47502249807](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47502249807). No real GSI was downloaded in this commit series; no A31 boot/flash result is claimed.

### 2026-12-05 — GSI archive selection and TAR detection hardening

- Replaced the `ustar`-magic-only TAR probe with Python's TAR parser in uncompressed mode. This recognizes legacy pre-ustar V7 TAR headers while requiring at least one parsed member, preventing arbitrary raw payloads from being misclassified as empty TAR archives. Compressed TAR streams remain handled by the existing decompression pipeline.
- Made canonical image selection fail closed when an archive contains multiple canonical system-image paths instead of silently selecting one. Generic vendor-named payload fallback remains available when no canonical image is present.
- Added regression coverage for legacy V7 TAR, ambiguous canonical image paths, and the existing archive formats. CI exposed issues in the initial regression fixture/detector; both were corrected and the final head passed.
- Final feature-branch validation at `4ada8bde7fcc451ae25f0d88adbc46cff7a57839`:
  - Port Evidence Pipeline: [47502937117](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47502937117) — success.
  - A31 GSI Port Engine: [47502937064](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47502937064) — success.
  - Compatibility Engine: [47502937225](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47502937225) — success.
  - ELF audit comparison: [47502937095](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/47502937095) — success.
- These are synthetic/unit/CI validations. The manual `gsi-port.yml` has still not been run against a real GSI input in this change set, and no physical A31 flash/boot is claimed.

### 2026-12-05 — three-round system repair engine (INET / linker / HAL / APEX / BPF)

- Added tools/a31_system_repair.py and regression tests. Round 1 applies only the narrowly safe, idempotent android.permission.INTERNET -> inet platform.xml mapping with XML validation, atomic write, SHA-256 provenance and a rollback backup; linker namespaces are parsed but not guessed or rewritten.
- Round 2 inventories HAL/VINTF/init/ELF evidence and can compare an explicitly supplied extracted vendor tree. It never copies guessed HAL binaries.
- Round 3 inventories APEX/CAPEX and BPF ELF objects; exact kernel .config is optional and absence is reported as unknown. Signed APEX/CAPEX and kernel code are never modified from a system-image workflow.
- The GSI workflow now emits three round reports and INET backups in the artifact. Six focused unit tests passed locally. GitHub Actions validation is pending; no A31 boot result is claimed.
- Full scope and limitations: docs/a31-system-repair-rounds.md.
### 2026-12-05 — read-only A31 Lumi donor comparison

- The real-GSI workflow now fetches the published A31 SM-A315F Lumi vendor ext4 donor and verifies its compressed SHA-256 (`a4c0fa5756b62c7e4d55940aed2bdf33cd4077dd89c8fbc93b1365b73d0c76df`) before mounting read-only.
- Round 2 compares system/vendor VINTF package/version/transport/FQName data, selected HAL ELF class/machine/SONAME/DT_NEEDED, basename-level provider availability, and linker namespace section inventories.
- This remains evidence gathering, not a blind HAL port: no vendor HAL binary, linker directive, SELinux rule, APEX payload, or kernel code is copied or changed. Runtime namespace/symbol compatibility and BPF verifier compatibility remain unproven without device logs and exact booted kernel config.
- Added a small `a31-system-audit-reports` GitHub Actions artifact, separate from the large system image, so the actual INET/linker/HAL/APEX/BPF reports can be retrieved and reviewed without downloading the multi-gigabyte image.

### 2026-12-05 — A31 kernel BPF baseline linked to GSI audit

- Verified A31 kernel source branch `A315FXXS5DXB1` at commit `66a5095b691ea5df4c416eedc6fa11890e6ce622`; `build_kernel.sh` selects `a31_defconfig`; Makefile version is 4.14.186.
- Added the exact source defconfig snapshot and provenance metadata to `evidence/`. The GSI audit parses it as a reference baseline, never as the final generated `.config`.
- Baseline: BPF, syscall, JIT, JIT_ALWAYS_ON, cgroup BPF, classifier BPF, BPF events and eBPF JIT enabled; NET_ACT_BPF disabled; DEBUG_INFO_BTF absent from the defconfig. The audit surfaces these gaps without changing kernel or system BPF files.
### Real-GSI parser correction

- Fixed VINTF child `<name>` parsing and separated manifest HAL declarations from compatibility-matrix requirements.
- Expanded BPF inventory to `.bpf` and `.o` objects, including ELF machine/class/section metadata, and installed binutils in the GSI runner for `readelf`.
- The first real run confirmed INTERNET already mapped to `inet` and found 53 APEX/CAPEX containers; its zero HAL/BPF counts were detector limitations, not absence claims.

- First real-GSI report: 20 stages completed; density 420 was normalized in four build.prop files; 50 BPF-related and 27 SELinux candidates, 53 structurally complete APEX/CAPEX containers, 14 VINTF XML files, 155 init services, 493 duplicate library basenames, and 21 generic XML parse failures were inventoried. These are review findings, not blanket repair directives. The corrected symlink-aware/ABI-aware HAL, linker and BPF scanners are being rerun against the same GSI and Lumi donor.

- Corrected donor-aware scan: 484 system VINTF entries vs 99 Lumi vendor entries; 37 ELF64 Linux-BPF objects, all carrying .BTF and .BTF.ext; 53 structurally complete APEX containers and no CAPEX containers. The 4.14.186 A31 defconfig reference lacks CONFIG_DEBUG_INFO_BTF, disables CONFIG_KPROBES and CONFIG_NET_ACT_BPF; the observed kprobe/BTF sections produce two feature-specific warnings. Exact built config/runtime verifier evidence remains mandatory. VINTF declaration and ELF candidate differences are inventory only, not compatibility verdicts.

- Critical VINTF finding: the A31 Lumi vendor manifest declares FCM target-level 4, while the GSI system tree only exposes framework matrix levels 7, 8, 202404, 202504 and 202604. AOSP requires exact level equality; no level-4 framework matrix was found. Do not patch target-level blindly.
- BPF feature audit: 37 BPF ELF objects carry BTF/BTF.ext; the selected A31 defconfig disables KPROBES despite one kprobe section and lacks DEBUG_INFO_BTF despite tp_btf/iterator sections. Exact built .config/runtime verifier evidence remains outstanding.

- The repair engine now streams direct APEX and CAPEX-wrapped payload images to temporary files, mounts supported ext4/EROFS payloads read-only with nosuid/nodev/noexec, indexes `.so` providers by ABI, and discovers linker configs inside APEX (including Runtime APEX). Mount failures are reported; payloads are never modified. Dependency candidates are checked against extracted system/vendor trees plus successfully mounted APEX payloads, but still do not prove runtime namespace visibility or symbol compatibility. APEX signature trust and activation remain unverified.

- APEX payload scan refinement: use matching `32-bit`/`64-bit` provider keys and parse linker namespaces from every mounted APEX containing `ld.config*`; initial pass mounted all 53 payloads, found five configs, and had zero mount errors.


- The real GSI port workflow now emits both EROFS compression variants from the same edited system tree: LZ4HC (`system-a31-<label>.img`) and standard LZ4 (`system-a31-<label>-lz4.img`). Each image is independently mounted read-only and checked against the same complete content/link manifest and density assertion before upload. The standalone `gsi_analyze.py` rebuild CLI remains intentionally restricted to standard LZ4 or uncompressed output.

- Latest integrated APEX scan (run #153): 53/53 payloads mounted read-only with zero scan errors; five APEX linker configs parsed; 1,063 APEX `.so` providers indexed (589 64-bit, 474 32-bit); the pre-expansion 52 DT_NEEDED not-found candidates now resolve by basename/ABI in the combined inventory (0 remain). This is not a runtime linker/symbol-resolution proof.

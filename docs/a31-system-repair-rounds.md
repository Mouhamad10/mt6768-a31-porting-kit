# A31 system repair rounds — evidence-gated implementation

This workflow processes an extracted system-side tree. It does not patch /vendor, the boot image, device tree, or the running kernel. The six requested work areas are grouped into three sequential rounds.

## Round 1 — INET repair + linker namespace audit

- INET is the one automatic mutation: find canonical etc/permissions/platform.xml (or system/etc/permissions/platform.xml for a merged tree), validate XML, and ensure android.permission.INTERNET maps to Linux group inet. The operation is idempotent, preserves other XML text, writes atomically, records before/after SHA-256, and saves the original in repair-backups/. Invalid XML or ambiguous blocks are not edited.
- Linker namespaces are parsed and reported. No search path, permitted path, or namespace link is guessed or rewritten. That requires the exact failing library, runtime namespace, target/vendor linker config and linker logs.

## Round 2 — HAL / VINTF / ELF evidence

- Inventory target VINTF HAL declarations, HAL-named shared objects and init service declarations.
- If a vendor tree is later supplied with --vendor-tree, compare its static VINTF entries and HAL-library basename/hash evidence with the system tree.
- Do not copy a vendor HAL into system just because its filename looks relevant. A real HAL repair must prove interface/version/transport, ELF class/machine/DT_NEEDED/symbol requirements, linker namespace visibility, SELinux service/file labels, and matching init registration. The tool intentionally refuses to invent a donor or overwrite libraries.

## Round 3 — APEX/CAPEX + BPF userspace/kernel evidence

- Inventory APEX/CAPEX container members and hashes. Signed payloads are not unpacked/repacked/replaced; changing a signed APEX/CAPEX invalidates its signature/AVB trust chain unless rebuilt and re-signed through the correct platform process.
- Inventory BPF-related .o files and inspect ELF machine metadata. An exact kernel .config may be supplied with --kernel-config; without it, the report explicitly marks kernel compatibility blocked/unknown. A defconfig is not treated as the final built kernel config.
- BPF compatibility additionally depends on the booted kernel verifier features, helper IDs, map types, BTF/CO-RE support, JIT, SELinux and Android bpfloader/libbpf contract. A GSI-only system image cannot change the kernel verifier or kernel BPF implementation.

## Run locally / in CI

```sh
python3 tools/a31_system_repair.py EXTRACTED_SYSTEM_TREE --apply-safe-inet --backup-dir repair-backups --report-dir repair-reports
# Optional, only with matching extracted donor and exact built kernel config:
python3 tools/a31_system_repair.py EXTRACTED_SYSTEM_TREE --vendor-tree EXTRACTED_A31_VENDOR --kernel-config EXACT_BOOTED_KERNEL_CONFIG --report-dir repair-reports
python3 -m unittest discover -s tests -p 'test_a31_system_repair.py' -v
```

The GSI workflow runs the safe INET operation after the existing 20-stage compatibility pass and includes all three JSON reports plus any INET backup in the output artifact. A successful run proves the automation and image rebuild completed; it does not prove HAL/BPF runtime compatibility or a physical A31 boot. Those require matching vendor/kernel evidence and a device boot with logs.

## Verified A31 Lumi vendor donor comparison

The GSI workflow downloads the published A31 SM-A315F Lumi vendor ext4 donor, verifies its compressed SHA-256 before decompression, mounts it read-only, and passes it to round 2. The report compares VINTF package/version/transport/FQName declarations, selected HAL-related ELF headers/SONAME/DT_NEEDED, basename-level dependency presence, and system/vendor linker namespace section inventories. These are static evidence only; no HAL library is copied and unresolved DT_NEEDED basenames do not prove runtime failure because Android linker namespaces and symbol versions still matter.

Donor asset: `vendor_a31_lumi.img.gz`; expected compressed SHA-256: `a4c0fa5756b62c7e4d55940aed2bdf33cd4077dd89c8fbc93b1365b73d0c76df`.

## Small report artifact

The workflow uploads `a31-system-audit-reports` separately from the multi-gigabyte system image. This keeps provenance, the 20-stage compatibility report, APEX audit, and the three repair-round JSON reports independently inspectable without downloading the full image. The report artifact is not a substitute for validating the rebuilt image or booting the device.

## A31 BPF kernel baseline evidence

The linked A31 kernel source branch `A315FXXS5DXB1` is at commit `66a5095b691ea5df4c416eedc6fa11890e6ce622`. Its `build_kernel.sh` explicitly selects `a31_defconfig`, and the source Makefile identifies kernel `4.14.186`. The selected defconfig enables `CONFIG_BPF`, `CONFIG_BPF_SYSCALL`, `CONFIG_BPF_JIT`, `CONFIG_BPF_JIT_ALWAYS_ON`, `CONFIG_CGROUP_BPF`, `CONFIG_NET_CLS_BPF`, `CONFIG_BPF_EVENTS`, and `CONFIG_HAVE_EBPF_JIT`; it disables `CONFIG_NET_ACT_BPF`. `CONFIG_DEBUG_INFO_BTF` is not present in the defconfig.

This is a verified build-input baseline, not the generated `out/.config` and not proof of the config in the kernel currently booted on the phone. The workflow reports it as a reference only. Do not claim full BPF support until the final `.config`, kernel version/build fingerprint, BPF object requirements, helper/map/verifier features and runtime bpfloader logs are matched.

## Dangling ELF symlink handling

The Lumi-vendor comparison encountered a dangling `*.so` symlink in the GSI system tree (`DrmBigdata/lib/arm64/libsec_wvkprov_serverHal.so`). The previous scanner attempted to hash the symlink target and terminated the entire compatibility run. The scanner now records `broken-symlink` plus the literal link target, skips ELF parsing for that entry, and continues collecting the remaining system/vendor evidence. This preserves the original image link and does not delete or repair it. A regression test covers the case.

## Real-GSI parser correction

The first ext4 GSI audit showed AIDL/HIDL HAL package names may be child `<name>` elements and Android BPF programs use `*.bpf` files. The parser now separates manifest HAL declarations from compatibility-matrix requirements and inventories `.bpf` plus `.o` objects with ELF machine/class/section metadata. The earlier zero HAL/BPF counters were parser blind spots, not evidence that those components were absent.

## HAL/VINTF scanner precision update

The HAL comparison now traverses symlinked system/vendor directory trees safely, discovers VINTF XML by parsed HAL declarations rather than filename assumptions, discovers linker configs through symlinked directories, separates ELF basename/SONAME comparison by 32-bit vs 64-bit library roots, and checks DT_NEEDED basename presence against the complete shared-library inventory instead of the HAL-filtered subset. This remains static evidence; it does not prove Android linker namespace loadability or symbol compatibility.

### GSI workflow trigger coverage

Changes to `tools/a31_system_repair.py`, `tools/linker_namespace_audit.py`, or its regression tests now trigger the real GSI workflow, not only unit-test CI. This ensures the updated audit implementation is exercised against the actual system image and A31 Lumi vendor donor.

## Real GSI evidence snapshot — run #127 (baseline before latest scanner commits)

Source: GitHub Actions run 47509536450, commit dddb9804cdad0f7622707b8bd5f6a464f0d3677f, artifact a31-system-audit-reports. The 20-stage audit and repair-report upload completed successfully. At the time this note was recorded, image repacking was still running; this report is audit evidence, not proof that the final image artifact had completed.

- Input provenance: selected member system.img; no extraction transformations. Source SHA-256 5597c5ee62415174ea223dcb6e7ff7cd050eec917e03bbb2637bce01e1d67031; normalized image SHA-256 1cd493bd43fedaa7932c7d9b6825e90b28752049c9040d1a494f3687c1661a39.
- INET: platform.xml already had the INTERNET -> inet mapping. Before/after SHA-256 matched; zero files changed by the repair rounds.
- HAL/VINTF: 484 parsed VINTF HAL entries, zero VINTF XML parse errors, 895 target-system HAL-related ELF entries, 703 donor-vendor HAL-related ELF entries, and 25 matching init service declarations. Static manifest inventory differences: 31 system-only and 92 vendor-only entries; static matrix inventory differences: 270 system-only and 7 vendor-only entries. These are inventory deltas, not VINTF compatibility failures: a full framework/device matrix solver is not run here. ABI-scoped library basename deltas are candidate inventories, not a list of files safe to copy.
- Linker: this baseline report recorded zero linker config files. A follow-up scanner change now traverses symlinked config directories; the baseline zero must not be interpreted as proof that the image has no linker configuration. The newer GSI run is required to validate that correction.
- APEX/CAPEX: 53 APEX containers were structurally complete; no CAPEX container was found in this image. Container structure does not establish signature trust, payload ABI compatibility, activation or successful boot.
- BPF: 37 ELF64 Linux-BPF objects were found. All 37 contained .BTF and .BTF.ext; 35 contained .maps. Section inventory includes tp_btf, iter, fuse, raw_tp, tracepoint, schedcls, skfilter and sockops. The selected A31 defconfig enables CONFIG_BPF, CONFIG_BPF_SYSCALL, CONFIG_BPF_JIT, CONFIG_BPF_JIT_ALWAYS_ON, CONFIG_CGROUP_BPF, CONFIG_NET_CLS_BPF and CONFIG_BPF_EVENTS; it disables CONFIG_NET_ACT_BPF and CONFIG_KPROBES, and does not contain CONFIG_DEBUG_INFO_BTF. Because this is only the source defconfig, it is a high-priority compatibility warning—not a verdict on the final built or currently booted kernel.
- No unsafe changes: no HAL binary, linker namespace directive, APEX/CAPEX payload or BPF object/kernel code was modified. No physical A31 boot test is claimed.

The subsequent commits 7ac5458, 125fbc8 and 58a12c8 refine ABI separation, BPF symlink traversal, and linker-config discovery. Their CI checks are evaluated separately; do not attribute those fixes to the older run #127 artifact.

## First real-GSI report findings (run 47508808976)

The first real run successfully completed all 20 compatibility stages and EROFS repacking. Its compact report artifact was inspected. Stage 1 normalized `ro.sf.lcd_density=420` in four build.prop files: `system/build.prop`, `system/system_ext/etc/build.prop`, `system/system_dlkm/etc/build.prop`, and `system/product/etc/build.prop`. No other compatibility-stage file changes were recorded.

Key inventory findings (review candidates, not automatic repair instructions):
- 50 BPF-related candidates and 27 SELinux policy candidates.
- 53 APEX/CAPEX containers reported structurally complete; signatures, payload ABI and activation were not verified.
- 225 HAL-named library candidates, 213 DEX/JAR candidates, 153 init RC files and 155 service declarations.
- 133 overlay candidates and 285 APK files.
- 14 VINTF XML files.
- 493 duplicate library basenames; duplicate names alone do not prove a conflict.
- 5 partition entries present and 2 absent in the system tree inventory.
- 3 SELinux file-context candidates.
- 21 of 925 XML files were not well-formed under the generic XML parser. Several Samsung files may be fragment-style or vendor-specific; none were rewritten.
- Four identity properties were absent from all build.prop files: `ro.vndk.version`, `ro.product.device`, `ro.product.model`, and `ro.build.fingerprint`. Their values must come from verified device/vendor identity rather than guessed defaults.

The first HAL-specific scanner initially missed child-element VINTF names and symlinked directories; the first BPF inventory also missed symlinked trees. These are fixed in the current scanner. The ABI comparator now separates 32-bit and 64-bit libraries and checks dependencies against the complete library inventory. The fresh GSI run is the authoritative recheck for these corrected reports.

## Follow-up audit after scanner fixes — run #130

GitHub Actions run 47509768538, commit 125fbc87aa4e89b280fa772b2807d3fd6956d858, completed the 20-stage compatibility engine and uploaded a fresh report artifact. The refreshed report retained the same measured counts: 484 VINTF declarations, 895 target-system HAL-related ELF files, 703 Lumi donor HAL-related ELF files, 25 init service declarations, 53 structurally complete APEX containers, and 37 BPF ELF64 objects with BTF/BTF.ext. It again recorded the INTERNET-to-inet mapping as already correct and no system-tree changes from the repair rounds.

The symlink-aware linker scan still found zero files matching ld.config* or linker.config.json in either the GSI system tree or the Lumi donor tree. This is now a result of the broader traversal, not the earlier pathlib-only scan blind spot; it does not prove that no runtime linker configuration is supplied through other mechanisms. The refreshed scan remains read-only.

The refreshed BPF inventory did not establish kernel compatibility: the exact generated .config and booted-kernel verifier evidence are still absent. No HAL, linker, APEX or BPF payload changes were applied. At the latest status check, the image repack stage was still running, so final image upload and physical boot remain unverified.

## VINTF comparison key correctness

The VINTF comparison key now includes each HAL interface name and its declared instances. This prevents AIDL declarations for the same package/version from collapsing into one set entry when they expose different interface instances. The report includes the interface/instance details in each static delta. A regression test checks that system `default` and donor `camera` instances remain distinct. This is still an inventory comparison, not a full libvintf compatibility-matrix evaluation.


## Corrected donor-aware HAL/BPF report (run 47509768538)

The symlink-aware v3 scanner produced 484 system-side VINTF HAL entries (31 manifest declarations and 453 matrix declarations) and 99 Lumi vendor-side entries (92 manifest declarations and 7 matrix declarations), with no VINTF XML parse errors. These raw declaration sets are not themselves a pass/fail compatibility result: framework compatibility-matrix requirements must be evaluated against the donor manifest at its declared FCM target level, and this report is not a full VINTF solver.

The scanner inventoried 895 selected system ELF candidates and 703 selected vendor ELF candidates, including one broken symlink in the system list and two in the vendor list. Candidate basename/SONAME differences are inventory only, not missing-HAL verdicts. 52 DT_NEEDED names were not found in the extracted system/vendor trees; APEX payload images were not expanded, so those names are not asserted to be truly unresolved. The next report schema labels this limitation explicitly.

The corrected BPF walk found 37 .bpf objects. All 37 are ELF64 with machine Linux BPF, and all 37 contain both .BTF and .BTF.ext. The A31 defconfig reference enables CONFIG_BPF, CONFIG_BPF_SYSCALL, and JIT, but does not set CONFIG_DEBUG_INFO_BTF and disables CONFIG_NET_ACT_BPF. Since the A31 source baseline is 4.14.186, these object requirements are a significant compatibility risk; exact built .config, verifier/helper/map support and runtime bpfloader evidence are still required. No BPF object or kernel code was modified.

The linker scanner found zero linker config files in the extracted system/vendor trees. This is an inventory result, not proof that runtime linker configuration is absent from activated APEX or other mount namespaces.


The AIDL parser also reads interface names from child <name> elements (the VINTF schema form), not only from an optional name attribute. The regression fixture now uses the child-element form and asserts the interface name survives the comparison.


The BPF audit now counts observed program section families and compares only features actually used by the discovered objects against the supplied exact .config or reference defconfig. It flags a disabled KPROBES option when a kprobe program is present, missing/disabled DEBUG_INFO_BTF when BTF/tp_btf/iterator evidence is present, and analogous FUSE, NET_CLS_BPF and BPF_EVENTS mismatches only when those section families occur. These remain configuration-level compatibility warnings; the exact generated .config and booted verifier behavior are still required for a final verdict.


## VINTF FCM-level blocker found in the real GSI + Lumi donor

The corrected report records the Lumi device manifest root attribute `target-level="4"`. The extracted system framework matrices declare levels `7`, `8`, `202404`, `202504`, and `202604`; no framework matrix with level `4` was found. AOSP's VINTF matching rule requires the device manifest `target-level` to exactly equal a framework compatibility-matrix `level`; otherwise there is no match (see https://source.android.com/docs/core/architecture/vintf/match-rules). This is a high-severity static compatibility blocker for this GSI/vendor pair. It must be resolved by using a framework that carries the matching FCM or by a fully validated vendor/FCM upgrade that implements every required HAL; do not simply edit target-level or copy a random old matrix.

The same report's observed BPF program-type audit flags two concrete reference-config gaps: one `kprobe` program section while `CONFIG_KPROBES` is disabled, and 16 `tp_btf`/iterator-related section occurrences while `CONFIG_DEBUG_INFO_BTF` is absent from the selected A31 defconfig. All 37 BPF objects are ELF64 Linux BPF and contain `.BTF` plus `.BTF.ext`. BPF syscall, base BPF, JIT, cgroup BPF, NET_CLS_BPF and BPF_EVENTS are enabled in the defconfig reference. This is a kernel compatibility risk, not a proof of runtime load failure; the exact built `.config` and verifier/helper/map support are still required.

## APEX payload-aware linker and dependency inventory

The repair tool now expands APEX/CAPEX payload images into temporary read-only loop mounts (ext4, then EROFS fallback), inventories `.so` providers by ABI, and discovers linker configuration inside the Android Runtime APEX. Mounts are always unmounted and payload files are never changed. This reduces false unresolved `DT_NEEDED` results caused by libraries living inside APEX; mount failures remain explicit in the JSON report. Signature verification and runtime linker namespace resolution remain separate checks.

## Confirmed FCM/BPF report — GSI run #145

Run 47511162633 (commit b400fda4ec5f6680c78dd2d5869b7d3c58646df1) completed the updated 20-stage audit and uploaded the compact reports. The report explicitly returned VINTF FCM status no-exact-framework-matrix, severity high: Lumi device manifest target-level 4; extracted framework matrix levels 7, 8, 202404, 202504 and 202604; matching framework matrix files: none. This follows the [AOSP VINTF matching rule](https://source.android.com/docs/core/architecture/vintf/match-rules), which requires `manifest.target-level` to exactly equal `compatibility-matrix.level`; it is a real static blocker for this GSI/vendor pair. The report has 484 system VINTF HAL declarations and 99 donor VINTF HAL declarations, zero VINTF XML parse errors, 895 target HAL-related ELF files and 703 donor HAL-related ELF files.

The same run found 37 ELF64 Linux-BPF objects. Section-prefix counts include 15 tp_btf, 1 iterator, 1 FUSE and 1 kprobe family (plus tracepoint, raw_tp, schedcls, skfilter, sockops and socket hooks). Against the reference A31 defconfig, it flags one kprobe program while CONFIG_KPROBES is disabled, and 16 tp_btf/iterator-related section occurrences while CONFIG_DEBUG_INFO_BTF is absent. This remains a reference-config warning; no generated/booted .config was supplied.

All 53 APEX containers were structurally complete; no CAPEX was found. The INTERNET-to-inet mapping was already correct and its before/after hashes match. The report lists 52 DT_NEEDED basenames not found in the extracted system/vendor trees, explicitly excluding unexpanded APEX payload images; these are not proven runtime-unresolved dependencies. The repair rounds changed no HAL, linker, APEX or BPF payloads. At report upload time, EROFS image repacking was still running.
### APEX linker/dependency index correction

The first read-only expansion mounted all 53 APEX payloads successfully and discovered five `ld.config.txt` files. The first pass exposed two indexing bugs: APEX provider ABI labels did not match the ELF resolver (`32-bit`/`64-bit`), and the linker parser was only invoked for Runtime APEX rather than every APEX containing linker config. The corrected pass aligns ABI labels and parses all five configs; it does not modify any payload.


### APEX scanner crash correction

The first integration attempt exposed an uninitialized per-payload linker-config flag when an APEX had no linker config. The scanner now initializes that flag for every payload, streams ZIP members directly to temporary files instead of reading entire payloads into RAM, mounts with read-only/nosuid/nodev/noexec options, and attempts a lazy unmount if normal unmount fails. A mocked-mount regression test covers both a payload without linker config and a Runtime-style payload with `ld.config.txt`. Donor-aware GSI run #153 confirmed the integrated scan end-to-end: 53/53 payloads mounted, zero mount/scan errors, 1,063 shared-library providers indexed (589 64-bit and 474 32-bit), and five APEX linker configs parsed into five runtime namespace sections (`imagecodec`, two `swcodec`, `mediacontextanalyzer`, and `conscrypt`). The DT_NEEDED basename candidates absent from the combined extracted system/vendor plus mounted APEX provider set fell from 52 in the pre-expansion report to zero. This is static basename/ABI evidence, not proof of linker namespace visibility or symbol-version compatibility.


### APEX payload scan results — run #153

The read-only payload scan completed for all 53 candidates and recorded no mount or scan errors. It found five `etc/ld.config.txt` files in Samsung imagecodec, Android media.swcodec, Samsung media.swcodec, Samsung mediacontextanalyzer, and Android conscrypt APEX payloads. Their parsed sections are recorded with the originating APEX name in `01-inet-linker.json`. The dependency resolver now sees 589 64-bit and 474 32-bit APEX `.so` providers; all 52 previously-not-found DT_NEEDED basenames are now present in the combined extracted system/vendor/APEX inventory. No APEX payload was modified and signature/activation validation remains out of scope.


AOSP's [FCM lifecycle](https://source.android.com/docs/core/architecture/vintf/fcm) lists Android 16's supported target levels as 6, 7, 8, 202404 and 202504; this custom GSI additionally carries 202604, but neither set includes level 4. AOSP also states that a device whose target FCM is outside the framework's supported set cannot upgrade to that framework release. Therefore this is not safely repaired by changing `target-level` to 7/202504: a vendor FCM upgrade requires implementing every newly required HAL version, updating the device manifest, and removing deprecated HAL versions. The safe paths are a framework image that genuinely includes FCM 4 or a full vendor/HAL upgrade validated against the new matrix.

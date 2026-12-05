# A31 GSI porting engine

This project is evolving from a system-image normalizer into an evidence-driven GSI porting kit for the Samsung Galaxy A31 (repository target: **SM-A315F**, MT6768). The target vendor documented in the repository is Samsung Android 12 (A315FXXS5DXB1) with a 4.14-era kernel baseline.

The historical Claude patch records are valuable knowledge, but they primarily identify their successful test target as **SM-A315G**. They are not a drop-in patch set for SM-A315F. Every donor-specific binary, DEX, policy, HAL or partition edit must be revalidated against the exact target artifact.

## Current workflow

Run **Actions → Port GSI for A31 → Run workflow** and provide a direct URL. For dynamic super input, set the exact `super_partition` name (`system` on non-A/B layouts, `system_a` or `system_b` on A/B layouts) and the LP metadata-copy index separately. For ZIP/7z/TAR archives containing more than one plausible system image, set the optional `archive_member` input to the exact relative member path. To inspect candidate members first, run `python3 tools/gsi_archive_inventory.py input.zip` (or the corresponding archive path). The inventory supports ZIP/TAR/7z, lists all image-like members separately from recognized system-image candidates, and sets `selection_required` only when multiple system candidates exist. The selector is not used for OTA payloads or super images.

The workflow currently performs these operations:

1. **Bounded download** — direct URL or GoFile share selection, with a 16 GiB intake limit.
2. **Safe container normalization** — uses tools/gsi_extract.py rather than extracting an archive wholesale. Supported inputs include raw system images, ZIP/7z/TAR containers with a recognizable system image, XZ/GZIP/LZ4/Zstandard wrappers and Android sparse images. The extractor requires a fresh output directory (no pre-existing `system.img` or report), refuses a symlink output directory, requires an exact archive member when selection is ambiguous, and verifies that `simg2img` output length exactly matches the sparse header's declared expansion.
3. **Filesystem classification** — ext4 and EROFS are currently editable/rebuildable. An unrecognized or unsupported payload is retained with an intake diagnostic artifact; it is not mislabeled as a successful port.
4. **Tree preparation** — ext4 is mounted read/write. EROFS is mounted read-only and copied with metadata preservation; the source mount and copied tree are compared before editing.
5. **A31 compatibility pass** — the current workflow applies the configured display-density value (default 420) and any supplied A31 overlay APKs. The 20-stage compatibility engine produces mostly static inventory and review findings; it does not automatically repair all reported subsystems.
6. **Read-only target/donor evidence audits** — when the published SM-A315G Lumi comparison image passes compressed and raw SHA-256 checks and mounts `ro,noload`, the workflow records its identity and runs split-SELinux CIL compilation, property-context comparison, system-tree inventory, system↔vendor ELF/SONAME/linker/APEX analysis, vendor HAL/init analysis, VINTF comparison, and the evidence-gated vendor↔GSI bridge audit. These results are comparative only: the donor is SM-A315G/A315GXXU5DXJ1, not the exact SM-A315F/A315FXXS5DXB1 target vendor. A separate writable copy may receive only a narrowly guarded bridge mutation; the original donor remains read-only and untouched. No donor finding certifies A315F compatibility.
7. **Rebuild** — `tools/erofs_rebuild.py` creates EROFS-only `system.img`; selectable encoders are LZ4 and LZ4HC (default level 12). EXT4 is an input/editable source format, not a final output format.
8. **Post-build verification** — verify EROFS magic, read-only mount, requested density, and compare the rebuilt tree against the source manifest, including available file hashes, types, modes, numeric uid/gid, timestamps, symlink targets, hard-link relationships and readable xattrs.
9. **Artifacts** — the system image, forensic verification reports, and optional GoFile mirror. If input normalization is blocked, upload intake diagnostics instead of pretending a port was produced.

A passing image-build workflow proves that the selected image could be normalized, edited, rebuilt and checked against the recorded tree metadata. It does **not** prove that Android boots or that hardware works.

## Supported intake versus unsupported adapters

| Input form | Current status |
|---|---|
| Raw ext4/EROFS system image | Supported |
| ZIP/7z/TAR containing a recognizable system image | Supported, bounded member extraction |
| XZ/GZIP/LZ4/Zstandard-wrapped system image | Supported |
| Android sparse system image | Supported through sparse-to-raw conversion |
| ZIP/7z with ambiguous or unrecognized member names | Supported with explicit `--member` exact-path selection; if omitted and ambiguous, extraction fails closed |
| OTA payload.bin or OTA ZIP containing payload.bin | Supported through pinned payload-dumper-go 2.1.0; system/system_a/system_b selection is explicit. If a separate system_ext partition exists, extraction succeeds but the port is gated; a read-only merge audit is available, while applying the merge and compiling/validating file contexts remain manual |
| Raw or Android-sparse dynamic super.img | Main GSI workflow detects LP geometry, extracts the explicitly selected logical system partition using pinned Alpine AOSP host-tool packages (`lpdump`, `lpunpack`, `simg2img`), then feeds that image into the normal ext4/EROFS pipeline. Separate system_ext is gated. LP metadata-copy index and exact partition name are separate inputs. No super repack |
| F2FS or unknown filesystem | Intake diagnostic only; no supported editable/rebuild path yet |
| Full Odin firmware / boot-vendor-odm package | Not a system-only GSI; requires a separate firmware workflow |

OTA payload extraction uses the upstream payload-dumper-go project at a pinned release and verified SHA-256; provenance is recorded in gsi/external_tools.json. For an archive with multiple plausible system images, first inventory candidates without extracting: `python3 tools/gsi_archive_inventory.py donor.zip --json archive-members.json`. Then pass the exact relative member path with `python3 tools/gsi_extract.py donor.zip normalized --member 'exact/path/system.img'`; omitting `--member` when selection is ambiguous is a hard error. The phrase “any GSI” is the target capability, not a claim about the current adapter coverage. Unsupported inputs should produce a useful inventory/diagnostic rather than being silently guessed or falsely reported as ported.

## Compatibility analysis and patch knowledge

- gsi/compat_engine.py inventories properties, BPF/APEX, framework/HAL candidates, init services, filesystem metadata, overlays/APKs, VINTF, partition scope and related static evidence.
- tools/port_pipeline.py correlates boot logs with target/donor inventories.
- tools/port_engine.py diagnoses boot-log signatures and emits only explicit, hash-guarded recipe proposals.
- gsi/patch_knowledge.json contains 59 historical patch records distilled from All_Systems_Patches_List.txt, ColorOS17_PYB110_Patches_Log.txt and RESUMEN_PROYECTO_A31.md. The Port Engine may surface entries when matching boot signatures occur. Knowledge matches are advisory only; none is auto-applied.

Binary offsets in the historical records do not include complete donor/target SHA-256 and ELF build-id identities. They are therefore manual-only references. Before any future binary patch can be proposed, the tool must verify the exact file hash, ELF build-id, architecture, file size, expected instruction bytes and surrounding control flow.

## Current cross-partition forensic audits and donor boundary

The current workflow downloads the published Lumi vendor reference `vendor-lumi-ext4-v1`, whose actual identity is **SM-A315G / A315GXXU5DXJ1**. It is a comparison-only donor for the SM-A315F target. The workflow verifies the compressed and decompressed SHA-256 values before a read-only `ro,noload` mount. Reports must preserve that identity; a shared MT6768 SoC does not make the donor an exact target match.

When the donor is available, the workflow compiles split SELinux CIL against the configured A31 policy ceiling and records whether the target kernel policy version is measured or assumed. It also runs property-context, system-tree, HAL/ELF/linker/APEX, vendor↔GSI bridge, vendor HAL/init and VINTF comparisons. These are static audits. A successful host CIL compile does not prove Android runtime policy load; a matching SONAME does not prove linker namespace visibility or ABI compatibility; a VINTF XML comparison does not prove HAL startup. `vendor-target-readiness.json` deliberately remains `BLOCKED_EXACT_SM-A315F_VENDOR_REQUIRED` while only the A315G donor is present.

The workflow's bridge apply step operates only on an isolated writable copy of the comparison donor, and only for exact evidence-gated mutations. It never converts that artifact into an A315F vendor image. The original donor is unmounted read-only and preserved. A315F vendor, ODM and optional vendor_dlkm/odm_dlkm provenance is still required before any target vendor repair can be proposed.

## A31 EROFS kernel evidence

The checked-in SM-A315F kernel source branch `Mouhamad10/SM-A315F:A315FXXS5DXB1` at commit `7094c6dc05cfe30576d0f01bf0109bcc1c369ed5` was inspected directly. Its `a31_defconfig` enables `CONFIG_EROFS_FS=y`, `CONFIG_EROFS_FS_ZIP=y` and `CONFIG_EROFS_FS_XATTR=y`. The corresponding `fs/erofs/` implementation contains both the legacy VLE compressed-inode layout and the flat-compression inode layout, and its decompressor uses LZ4. The EROFS security-label Kconfig option defaults to enabled when xattrs are enabled.

This statically supports generating EROFS images with LZ4 or LZ4HC encoding for this kernel source. LZ4HC is an encoder-side compression-level choice; the kernel decodes the resulting LZ4 stream with its LZ4 decompressor. It does **not** establish that a particular built kernel binary has those options, nor does it replace a mount test using the exact kernel Image and generated image. The CI workflow's read-only mount is performed by the Ubuntu host kernel; it is not an A31 device-kernel test. The target profile therefore records the source/config evidence separately from A31 runtime validation, which remains NOT TESTED.

## Target facts that must not be guessed

1. **Model variant:** the repository target is SM-A315F, while the historical patch records name SM-A315G. Shared MT6768 hardware is not proof of identical vendor artifacts.
2. **System partition capacity:** the records contain two different values, 5,995,782,144 and 5,988,556,800 bytes. The actual target size must come from the selected model/firmware's LP metadata or device block map. The workflow accepts this exact value as system_partition_limit_bytes and rejects output larger than it; if omitted, the report marks capacity NOT_ASSESSED.
3. **Android API ceiling:** an earlier summary calls API 36.0 the ceiling, while the later ColorOS 17 / SDK 37 record documents boot-to-UI after extensive ROM-specific changes. There is no universal API ceiling; compatibility is per build and subsystem.
4. **system_ext:** the documented A31 target layout merges system_ext content beneath system. Do not assume a separate system_ext logical partition is required.
5. **Vendor scope:** audio, RIL, sensors, camera HAL, VINTF and other vendor-side fixes cannot be solved by editing a system-only GSI. They require the target vendor/ODM/boot evidence and, where necessary, a separate vendor or firmware workflow.

## What is not yet automatic

- Applying a separately extracted system_ext partition into the A31 system tree with file-context/VINTF validation. A read-only conflict/placement audit exists; it does not copy files or apply a merge.
- Applying incremental OTA payloads that require base images.
- Resolving ambiguous archive members through a user-selectable member list.
- A fully verified device/firmware profile with exact partition capacity, super layout, vendor API, VNDK and SELinux mapping.
- Turning static BPF, ELF, VINTF, linker, APEX, SELinux, init and DEX findings into validated patch plans.
- Syntax-aware and ABI-aware application/rollback for binary, DEX, SELinux and VINTF edits.
- Runtime validation on an actual SM-A315F. GitHub Actions cannot establish boot success.

## Safe operating rule

### Dynamic super extraction

Use the separate read-only adapter after installing matching AOSP host tools (`lpdump`, `lpunpack`; and `simg2img` for Android-sparse input):

```bash
# For a raw super image, inspect exact partition names directly:
lpdump --slot=0 --json super.raw.img
# For an Android-sparse super image, first convert a copy for inspection:
simg2img super.img super.raw.img
lpdump --slot=0 --json super.raw.img
# The adapter accepts either raw or sparse input and unsparses internally:
python3 tools/super_image_extract.py super.img extracted-super --slot 0 --partition system_a --partition vendor_a --partition product_a
```

Omit repeated `--partition` arguments to extract all logical partitions from the selected metadata slot. Both the standalone adapter and integrated pipeline require exact partition names from the selected LP metadata; they do not guess or rewrite suffixes. For example, an A/B layout may expose `system_a` and `system_ext_a`, while an unsuffixed layout may expose `system` and `system_ext`.

The integrated pipeline can inspect a chosen logical partition and optionally extract a separate `system_ext` image for audit:

```bash
python3 tools/gsi_pipeline.py super.img report --super-image --lp-slot 0 --lp-partition system_a --lp-extra-partition system_ext_a
```

It records the LP extraction report separately from filesystem inspection and marks the system_ext merge as `NOT_PERFORMED`; it does not copy files into system or alter SELinux/VINTF metadata. Replace the example names with the exact names returned by `lpdump`. The `--slot` value selects the LP metadata copy, not the Android active slot and not a partition suffix. The adapter passes the index to AOSP tools and does not infer slot names; the selected AOSP tool version must support the metadata format and slot semantics in the supplied image.

The adapter validates the canonical AOSP `lpdump --json` schema, requires exactly one backing physical block device, rejects unsafe/duplicate names, static entries and invalid sizes, enforces input/expanded/output byte limits and a free-space preflight, extracts into a private staging directory, verifies the output set and every output length against LP metadata, checks the source image did not change, hashes the results, and publishes only after all checks pass. The main GSI workflow uses an isolated Alpine 3.24 container pinned by image digest and exact `android-tools-*` package versions; the host never executes the container's musl binaries directly. Sparse images are converted with `simg2img` first because AOSP `lpunpack` rejects Android-sparse input. It never writes to the input image. The report is `super-extraction-report.json`.

Multi-device super layouts are deliberately rejected: the current adapter does not yet accept the additional backing super images required by AOSP `lpunpack`. The host tools should come from the same AOSP build/toolchain revision. The project does not download or silently substitute third-party `lpdump`/`lpunpack` binaries. Extraction is not a system_ext merge, filesystem rebuild, super repack, flash or device boot test.

### system_ext merge audit (read-only)

When a donor `super.img` contains a separate system_ext logical partition, extract the selected system and system_ext images into separate trees, then audit the proposed A31 merge prefix explicitly:

```bash
sudo python3 tools/system_image_extract.py system_a.img system-tree
sudo python3 tools/system_image_extract.py system_ext_a.img system-ext-tree
```

Use the exact LP partition names reported by `lpdump` (unsuffixed names on non-A/B layouts).

```bash
python3 tools/system_ext_merge_audit.py system-tree system-ext-tree \
  --target-prefix system_ext \
  --target-profile gsi/target_profiles.json --device SM-A315F \
  --report system-ext-merge-audit.json
```

The tool is audit-only. It inventories file types, hashes, modes, ownership, timestamps, readable xattrs, internal/external hardlinks, symlinks and destination collisions; it also checks VINTF XML syntax and reports duplicate HAL identities even when versions differ. Donor and target file_contexts candidates are inventoried, including whether their text mentions `system_ext`. SELinux policy/file-contexts, init, VINTF, framework, ELF and privileged-app paths are explicitly flagged for subsystem validation. A path collision, metadata difference, unreadable xattr or duplicate HAL is not silently resolved. The report's `merge_readiness` is `BLOCKED` for hard conflicts/external hardlinks, `REVIEW_REQUIRED` for metadata/xattr/VINTF/symlink issues, or `MANUAL_VALIDATION_REQUIRED` when no structural conflict was found; none of these states authorizes automatic application.

The A31 profile pins the destination prefix to `system_ext` using the AOSP placement rule for devices without a separate system_ext partition. If the GSI contains the known AOSP compatibility symlink `/system/system_ext -> /system_ext`, the audit reports that it needs manual replacement and never follows it. External hardlinks and unsafe destination symlinks are blocking conditions. The target prefix is mandatory and must match the profile; it is not inferred from a donor ROM. No file is copied or modified, and `automatic_apply_allowed` is always false until a separate apply stage has exact target fstab, SELinux relabeling and VINTF validation.

AOSP placement reference: `https://source.android.com/docs/core/architecture/partitions/shared-system-image`.

The engine must prefer **inspect → prove applicability → generate a guarded plan → apply transactionally → verify → rollback on mismatch**. A patch name or a successful boot on another A31 variant is not sufficient evidence. Do not apply a donor offset to a different file build, do not remove services based only on their names, and do not alter vendor/boot/metadata partitions from a system-only workflow.


## Framework / DEX / ART audit

The main GSI workflow runs the read-only Stage-4 companion `tools/framework_dex_audit.py` and publishes `framework-dex-audit.json` in the filesystem-verification artifact. It validates DEX structural integrity (magic/version, header, declared size, endian tag, Adler-32 and SHA-1), inventories framework JARs and ART ODEX/VDEX/OAT/ART candidates, and records explicit bootclasspath-reference strings found in bounded configuration text. It does not alter framework files, patch DEX, or claim ART/boot compatibility. Detailed scope, limits and interpretation are in [framework-dex-audit.md](framework-dex-audit.md).


## HAL / ELF / Android Linker audit (Stage 5)

The GSI workflow runs `tools/hal_elf_linker_audit.py` read-only and includes `hal-elf-linker-audit.json` in its filesystem-verification artifact. Since the GSI intake does not include the matching SM-A315F vendor/odm tree, dependencies that may be satisfied by vendor are explicitly marked `not_assessed_without_vendor_tree`; they are not misreported as missing libraries. To perform cross-partition resolution, run the tool with `--vendor-tree` pointing to the exact target-build vendor/odm extraction. See [hal-elf-linker-audit.md](hal-elf-linker-audit.md).

## Reversible platform.xml group patch (new)

`tools/platform_xml_gid_patch.py` provides a conservative, opt-in patch for the historical
zygote/platform-permission failure mode caused by a `<group gid="…"/>` reference that has no
matching group name or numeric GID in the supplied Android group databases.

- It requires at least one readable group database and exactly one supported `platform.xml` path.
- It parses the XML before and after transformation, removes only self-closing `group` entries
  whose GID is absent from the supplied database(s), and preserves known names/numeric IDs.
- Default mode is dry-run. `--apply` creates a byte-for-byte backup and verifies the resulting
  SHA-256; malformed XML, missing group databases, symlinks, ambiguous target paths, and failed
  verification fail closed.
- Example: `python3 tools/platform_xml_gid_patch.py sysroot --report platform-gid-patch.json`
  followed by manual review, then add `--apply` only when the group database is authoritative
  for the exact target firmware.
- The workflow's SM-A315G Lumi image is a comparison-only donor, not the SM-A315F stock vendor.
  Do not pass that donor as authoritative evidence for this patch on SM-A315F. No vendor files
  are changed by this tool.

The patch is deliberately not auto-applied by the GSI workflow until an exact SM-A315F vendor
group database is available; using the SM-A315G comparison donor to delete groups could break
permissions on the target.


## Exact A315F stock Vendor and LP capacity boundary (2026-12-05)

Use the authentic Samsung FUS SM-A315F A315FXXS5DXB1 Vendor artifact (Actions run `47381622264`) as the target-side comparison tree. Verify its provenance, SHA-256 and LP metadata before mounting read-only. The A315G Lumi image remains a separate historical donor; it is not an A315F patch base.

The FUS LP metadata reports a 4,282,175,488-byte stock System partition and 589,725,696 bytes of main-group headroom. The current 4,556,623,872-byte EROFS output exceeds stock System by 274,448,384 bytes. The 1-MiB-aligned candidate is 4,557,111,296 bytes and fits the stock group headroom on paper, but this is not resize authorization. Capture live-device `lpdump`, metadata slots, active System block size and alignment before any resize or flash.

The build workflow now runs exact-hash default-permissions XML repairs, exact-pair property-context repair, matrix-aware VINTF parsing scoped to VINTF directories, split SELinux CIL compilation with secilc/libsepol 3.11-1, and an A31 System/Vendor pair assessment. The A315F 4.14.186 kernel source lacks netlink_xperm; a host secilc compile is therefore kept separate from the target-kernel feature gate. No static audit establishes physical bootability.

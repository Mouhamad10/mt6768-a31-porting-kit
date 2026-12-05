# GSI porting automation

The `.github/workflows/gsi-port.yml` workflow accepts a direct GSI download URL and creates an image artifact with source provenance and compatibility reports.

## Accepted inputs

The intake path is deliberately permissive:

- Raw `.img` or other raw payloads.
- XZ, gzip, bzip2, Zstandard, and LZ4-compressed payloads (the required command-line decompressors are installed by the workflow).
- Android sparse images (converted to raw when `simg2img` is available).
- ZIP and TAR archives, including compressed TAR streams such as `.tar.gz` (outer compression is removed before selecting the inner image member).
- **7z archives remain supported**; extraction is streamed with an expanded-size limit and does not expand archive paths into the workspace.

Archive selection prefers one unambiguous canonical Android system-image member. Multiple canonical image paths are rejected rather than silently choosing one. If no canonical member exists, the extractor falls back to image-like members and then the largest non-metadata file. TAR detection uses Python's archive parser, including legacy V7 TAR headers; compressed TAR streams are normalized safely.

The default expanded payload ceiling is 8 GiB and is configurable in the extractor CLI. This is a resource-safety limit, not a filesystem compatibility filter.

The intake does not reject a payload because of its ABI/architecture label (arm64, arm32, x86, or x86_64). Acceptance is only an intake/packaging decision: the Galaxy A31 is ARM64, so a non-ARM64 GSI is not expected to boot on it.

## Filesystem handling — no format-based rejection

- **ext4:** mounted read/write, processed by the A31 system recipe, rebuilt as the selected output format.
- **EROFS:** mounted read-only, copied to an extracted tree, processed by the A31 system recipe, and rebuilt as the selected output format.
- **F2FS and every other/unknown signature:** accepted and preserved byte-for-byte as a passthrough image. The workflow does not try to mount, rewrite, or convert a filesystem it cannot safely edit.

Passthrough is intentionally honest: the image is delivered, but no A31 system recipe, compatibility pass, density injection, or bootability claim is made. A filesystem that cannot be safely edited is not a reason to reject the GSI.

The workflow's output format option still selects EROFS or ext4 for images that enter the editable-tree path. EROFS uses LZ4HC compression. Passthrough images retain their original filesystem and bytes regardless of that output-format setting.

## Source integrity and artifact provenance

Before normalization, the workflow hashes the exact downloaded file. The extractor independently hashes the same source and the normalized payload; the workflow compares the two source hashes before any edit.

The artifact includes:

- `source.sha256`: SHA-256 of the exact downloaded file.
- `source-provenance.txt`: source hash, normalized-payload hash, selected archive member, and transformations.
- `extract-report.json`: machine-readable source/output hashes, selected member, transformations, filesystem hint, size limit, and explicit non-claims.
- `compat-report.json`: 20-stage A31 system compatibility report for editable ext4/EROFS trees; passthrough mode records that tree editing was skipped.
- `apex-audit.json`: stage-three APEX/CAPEX structural audit for editable trees; passthrough mode records that it was not run.

## Stage 3 — APEX/CAPEX audit

The compatibility engine's stage 3 invokes `tools/apex_audit.py`. It inspects APEX/CAPEX container structure without extracting or replacing signed payloads:

- Flat APEX: checks for exactly one `apex_manifest.pb`, `apex_payload.img`, and `apex_pubkey`.
- CAPEX: checks for exactly one `original_apex` wrapper member.
- Records container SHA-256, member names/sizes, and hashes for bounded-size members.
- Reports incomplete/opaque containers for review instead of silently skipping them.

This is structural inspection only. It does not cryptographically verify signatures, unpack payload filesystems, prove ELF/HAL compatibility, or establish runtime activation. No APEX is copied, replaced, or modified.

## What this workflow proves — and what it does not

Synthetic CI tests cover archive path safety, duplicate-member and ambiguous canonical-member rejection, generic archive member names, legacy V7 TAR, 7z streaming selection, gzip/XZ/bzip2/Zstandard/LZ4 normalization, size limits, F2FS/unknown passthrough payload preservation, source-vs-output checksum semantics, and APEX/CAPEX structure.

A successful GitHub Actions run proves that the automation completed for the tested input. It does not prove that a particular GSI boots on the A31. Real device compatibility still requires flashing and booting the exact output on the SM-A315F, then collecting logs for any failures.

## Running

1. Open Actions → **Port GSI for A31 (SM-A315F)** → Run workflow.
2. Supply a direct GSI URL and choose the output label/density/format.
3. Download the `a31-system-image` artifact and inspect the included provenance and compatibility reports.
4. Only flash after independently checking the exact image, device variant, recovery/fastbootd path, and rollback plan.

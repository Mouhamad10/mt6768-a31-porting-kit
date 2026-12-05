# GSI porting automation

Give the [`gsi-port.yml`](../.github/workflows/gsi-port.yml) workflow a **GSI URL** and it does the
deterministic half of "porting a GSI to the A31":

1. Downloads the GSI from the URL.
2. Normalises it: decompresses `.xz` / `.gz` / `.zip` / `.7z`, converts an Android **sparse** image
   to raw, and validates it is an `ext4`/`erofs` system image.
3. Builds an **A31 flashing kit** ZIP (fastbootd/recovery steps + the vbmeta-disable note), uploaded
   as an artifact. Optionally (toggle `attach_image`) it also converts and uploads the flashable
   `system` image itself.

## What is and isn't automatable (be realistic)

- **Deterministic (this workflow):** fetch, decompress, sparse↔raw, validate, and package the flash
  steps. This always works and saves you the manual conversion.
- **Not automatable from CI:** making a *specific* GSI actually boot and have working RIL, sensors,
  fingerprint, etc. That depends on the GSI build vs. the A31's A12 vendor, and can only be
  confirmed by **flashing and booting on the device**. CI has no A31 to boot on. The common per-GSI
  fixups are listed in the flashing kit's README.

## Picking a GSI that has a chance on the A31

- **arm64, A-only** (the A31 is A-only, not A/B).
- Start with a **vndklite** + **permissive** build to confirm the base boots, then move to a normal
  enforcing build.
- Android 13–16 GSIs commonly boot on an A12 vendor with vndklite; a GSI that demands a newer vendor
  than A12 would need a separate vendor port.

## Flow

1. Run the workflow with your GSI URL → download the flashing kit (and optionally the image).
2. Follow the kit's README: fastbootd, disable vbmeta, `fastboot flash system`, wipe data.
3. If it bootloops or a subsystem is dead, try a different GSI variant (type/version/permissive) —
   that trial-and-error is the real "porting", and it is done on the device, not in CI.


## Source integrity and artifact provenance

The manual GSI workflow now uses the same bounded extractor covered by
`tests/test_gsi_extract.py`; it no longer performs an unrestricted `unzip`/`7z` extraction
inside the workflow shell.

The workflow accepts ext4, EROFS, F2FS, and unrecognized/future filesystem signatures. ext4/EROFS enter the editable-tree path; F2FS and unknown filesystems are preserved byte-for-byte as passthrough artifacts instead of being rejected. Passthrough means no A31 system recipe, filesystem conversion, or compatibility claim is made.\n\nThe artifact contains:

- `source.sha256`: SHA-256 of the exact downloaded file (the complete archive/compressed
  payload when the input is an archive or compressed image).
- `source-provenance.txt`: source hash, normalized image hash, selected archive member, and
  normalization transformations.
- `extract-report.json`: machine-readable source/output hashes, selected member, transformations,
  filesystem hint, size ceiling, and explicit non-claims about filesystem extraction/boot testing.

The workflow recomputes the downloaded-file SHA-256 and compares it with the extractor report
before continuing. This proves byte-level input provenance and normalization integrity; it does
not prove that the image is compatible with the A31 or boots. Synthetic unit tests validate ZIP
path traversal resistance, duplicate-member rejection, gzip/XZ normalization, extraction limits,
and source-vs-output checksum semantics. The actual remote GSI workflow still requires an
authorized URL and a real workflow run before it can be called end-to-end verified.


## Stage 3 — APEX/CAPEX compatibility audit

The compatibility engine's stage 3 now calls `tools/apex_audit.py`. It inspects APEX and CAPEX container structure without extracting or replacing signed payloads:

- Flat APEX: checks for exactly one `apex_manifest.pb`, `apex_payload.img`, and `apex_pubkey`.
- CAPEX: checks for exactly one `original_apex` wrapper member.
- Records container SHA-256, member names/sizes, and hashes for bounded metadata members.
- Reports incomplete/opaque containers as review findings instead of silently skipping them.
- Does not claim cryptographic signature validity, payload ABI compatibility, or runtime activation.

The GSI workflow attaches `apex-audit.json` and the 20-stage `compat-report.json` to the image artifact. In passthrough mode the reports explicitly say that filesystem-tree analysis was not run.

# EROFS dual-mode rebuild and post-build verification (Stage 7)

## Supported output

`tools/erofs_rebuild.py` emits EROFS only and supports:

- `lz4` via `mkfs.erofs -zlz4`
- `lz4hc` via `mkfs.erofs -zlz4hc,<level>`, level 1–12
- `none` for explicit uncompressed EROFS

The GSI workflow defaults to LZ4HC level 12 and keeps LZ4 selectable. It does not emit ext4 or ZIP output.

## Safety and verification

The rebuild is staged in a temporary file outside the source tree. The output is not replaced until `mkfs.erofs` produces a non-empty image and `fsck.erofs --extract` succeeds (when fsck.erofs is available). A failed fsck discards the staged output and preserves any prior output image.

The GSI workflow then:
1. Snapshots the complete edited tree, including content hashes, file type, modes, uid/gid, mtime, symlink targets, hard-link groups and readable xattrs.
2. Rebuilds the image with the selected EROFS compression.
3. Mounts the rebuilt image read-only.
4. Confirms the requested LCD density survived.
5. Compares the rebuilt image against the full source metadata manifest.
6. Publishes `erofs-rebuild-report.json`, `source-metadata.json` and `output-metadata-check.json`.

The regression workflow builds, mounts and checks both LZ4 and LZ4HC outputs from the same fixture, including file contents and symlink target. It also exercises a real AOSP sparse dynamic-super round-trip for both logical slots.

## Verified real One UI 9.5 build evidence

GitHub Actions run `47299303600` (`Port GSI for A31 (SM-A315F)`, completed successfully on 2026-12-04) processed the One UI 9.5 RAW EXT4 source and produced:

- Output: `system.img`, EROFS, LZ4HC level 12
- Size: `4,556,623,872` bytes
- SHA-256: `aa7770b32064c8f9afe2478fff791ff8287571faa1416d8e002711712b941409`
- `fsck.erofs`: PASS
- Read-only mount and density verification: PASS
- Full metadata comparison: PASS
- Expected entries: 8,147; missing/extra/changed: 0

That run did **not** receive an explicit `system_partition_limit_bytes` input, so its workflow correctly recorded capacity as `NOT_ASSESSED`; the output size is below the known A31 limit of `5,995,782,144` bytes, but the run itself did not certify that gate. The workflow now defaults the capacity input to the known A31 value and allows an explicit override if the target partition differs.

A successful EROFS build and metadata comparison do not prove Android boot, HAL registration, radio, camera, audio or kernel compatibility. No physical-device boot is claimed by these tests.

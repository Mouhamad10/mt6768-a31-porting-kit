# Dynamic super.img extraction

`tools/super_image_extract.py` is a read-only intake adapter for Android dynamic-partition images. It extracts logical partition image files from raw or Android-sparse `super.img` files; it does not modify, repack, flash, or merge partitions.

## Dependencies

The adapter uses matching AOSP host utilities:

- `lpdump` with `--slot=N --json` support.
- `lpunpack` with `--slot=N --partition=NAME` support.
- `simg2img` only for Android sparse super images.

Use AOSP `system/extras/partition_tools` tools built for the host platform. Do not substitute third-party Python LP parsers or tools that do not implement the AOSP LP metadata format. The adapter accepts explicit executable paths through `--lpdump`, `--lpunpack`, and `--simg2img`, or resolves those names from `PATH`.

## Usage

Detect raw or Android-sparse LP geometry without unsparsing the entire image:

```sh
python3 tools/super_image_extract.py super.img --detect
```

The command prints `android_dynamic_super` and exits 0 when LP geometry is found; otherwise it prints `not_super` and exits 1. For sparse input it inspects RAW chunks for LP geometry magic without fully unsparsing the image. This is a geometry prefilter, not a substitute for the subsequent `lpdump` metadata validation.

Extract the explicitly named A-side logical partition using metadata copy 0:

```sh
python3 tools/super_image_extract.py super.img extracted-super --partition system_a --slot 0
```

Extract the explicitly named B-side logical partition using metadata copy 0:

```sh
python3 tools/super_image_extract.py super.img extracted-super-b --partition system_b --slot 0
```

Extract additional partitions by repeating `--partition`:

```sh
python3 tools/super_image_extract.py super.img extracted --partition system_a --partition vendor_a --partition product_a --slot 0
```

Partition names are exact metadata names. A/B images commonly expose both `system_a` and `system_b`; select the desired one explicitly. Non-A/B images commonly use the unsuffixed name `system`. If a selector is absent, extraction stops.

**Important:** `--slot` selects the LP metadata copy, not Android's active boot slot and not the `_a`/`_b` partition suffix. These are independent dimensions. For example, `--slot 1 --partition system_a` still selects the exact `system_a` entry from metadata copy 1. Do not infer the bootable/active slot from the metadata-copy number.

By default, omitting all `--partition` arguments extracts every partition listed by the selected LP metadata copy. For A/B images this can include both `_a` and `_b` partition names; use explicit exact selectors for one partition set.

## Safety and verification

Before invoking `lpunpack`, the adapter:

1. Rejects symlink inputs/outputs, non-regular inputs, invalid slots, and overlapping paths.
2. Enforces a 16 GiB input/expanded-super limit and a 16 GiB selected-output limit by default.
3. Validates Android sparse header geometry before invoking `simg2img`, then checks the exact expanded byte count.
4. Reads LP metadata using `lpdump`'s canonical JSON schema, validates the single backing block device and its declared size against the raw image, requires a valid partitions array/group/dynamic marker, and rejects unsafe names, duplicate names, invalid sizes, non-sector-aligned sizes, and non-dynamic entries.
5. Uses a private staging directory and only publishes after extraction succeeds.
6. Checks the exact set of output filenames and each extracted image's size against LP metadata.
7. Records SHA-256 for the input and every extracted partition image, along with LP metadata slot, backing block-device geometry, group, and tool paths.

An existing non-empty output directory is never overwritten. A failed extraction removes its staging directory and does not publish partial output. The sparse-to-raw intermediate is deleted before publishing.

## Scope limitations

- The slot number selects the LP metadata copy; it is not inferred from a connected phone's active slot.
- A/B partition suffix selection is explicit and does not imply that the chosen slot is currently bootable.
- Extraction does not merge a separate `system_ext` partition into the A31 system tree.
- It does not repack `super.img`, change partition groups/capacities, or create flashable firmware.
- Host extraction and filesystem inspection do not prove compatibility with the SM-A315F vendor/kernel or successful boot.
- The caller must independently confirm exact target partition capacity before treating any rebuilt image as flash-ready.

See `docs/06-gsi-porting.md` for the overall GSI workflow and remaining integration limits.

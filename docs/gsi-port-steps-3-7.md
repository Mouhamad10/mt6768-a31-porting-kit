# GSI Port Engine: steps 3–7

## 3. Multi-image archive inventory and safe selection

Inventory ZIP/7z/TAR members before extraction. Prefer explicit system image names and never guess that the largest image is system. Extraction is member-focused and bounded; archive paths are not unpacked wholesale. Ambiguous archives must produce a candidate inventory or request explicit member selection rather than silently choosing vendor/boot/product data.

Current adapters handle recognizable system image members, compression/sparse wrappers, raw OTA payload.bin and OTA ZIP payloads through pinned payload-dumper-go. A/B payloads require an explicit slot when both system_a and system_b exist. If payload extraction finds a separate system_ext partition, the workflow extracts it for diagnostics but gates the port until its merge and file-context/VINTF mapping are validated. Dynamic super.img still needs a dedicated LP metadata adapter.

## 4. Layout and mount-reference analysis

Scan extracted trees for fstab, first-stage mount, logical-partition, partition-name and system_ext references. The documented A31 target merges system_ext content beneath system; do not report a separate system_ext partition as required by default. Findings are evidence, not a resolved target LP map. The exact target model and firmware's super metadata remain authoritative.

## 5. A31 compatibility report

Separate facts from unknowns: filesystem, image metadata, tree structure, properties, BPF/APEX inventory, ELF dependencies, VINTF, init and SELinux candidates versus unverified vendor HAL/API compatibility, kernel ABI and runtime behavior. No static report can certify bootability.

## 6. Reversible recipes and historical patch knowledge

Recipes are declarative and hash-guarded. The historical patch knowledge base records applicability conditions, source provenance, evidence requirements and verification. Knowledge matches are review-only; no historical offset, service-disable suggestion or donor file is auto-applied. Binary patches require exact SHA-256, ELF build-id, architecture, file size, expected bytes and control-flow review.

## 7. Rebuild and validation

EROFS output supports:
- standard LZ4: mkfs.erofs -zlz4
- LZ4HC: mkfs.erofs -zlz4hc,12 by default, with levels 1–12 configurable

The workflow validates the completed filesystem, mounts it read-only, checks the requested density and compares content plus metadata (mode, uid/gid, mtime, xattrs, symlinks and hard-link relationships) against the pre-build tree. Output-size/target-partition capacity is certified only when the exact system logical-partition limit is supplied in the workflow input. If it is blank, the image may still be built but the report marks capacity NOT_ASSESSED. The A31 records disagree on the system partition limit; do not label an image flash-ready until the exact target capacity is verified. These checks do not constitute device boot testing.

# System image extraction and metadata fidelity

tools/system_image_extract.py is a read-only extraction helper for raw ext4 and EROFS images:

- ext4: root-only read-only loop mount with `ro,noload` (no journal replay), `cp -a`, and root-directory metadata restoration
- EROFS: root-only read-only loop mount, `cp -a`, and root-directory metadata restoration

It reads only the filesystem magic offsets when classifying an image; it does not load a multi-gigabyte image into memory merely to inspect its header. Android sparse images and compression wrappers must be normalized first. The destination must be empty.

**Important:** both extraction paths require root and host-kernel filesystem support. The ext4 mount uses `noload` to avoid journal replay. `cp -a` plus root-directory restoration is intended to preserve metadata, but it is not proof by itself. Capability xattrs and SELinux labels must still pass the separate tree metadata audit before a rebuild is trusted. The system_ext audit also checks whether the host has a mounted SELinux LSM; without it, `security.selinux` visibility is marked incomplete and cannot be treated as verified.

## Metadata verifier

tools/tree_metadata.py snapshots and compares:

- file content SHA-256 and size;
- root-directory and descendant file types and permission/special mode bits;
- numeric uid/gid;
- mtime in nanoseconds;
- symlink targets;
- hard-link path groups;
- all readable extended attributes, including SELinux labels and file capabilities.

Example:

    sudo python3 tools/tree_metadata.py snapshot source-tree source.json
    sudo python3 tools/tree_metadata.py compare source.json rebuilt-tree --report comparison.json

A mismatch returns a non-zero exit status. The snapshot includes the root directory itself. The copy-root command transfers root-directory ownership, mode, xattrs and timestamps when copying a mounted image tree. The verifier does not repair descendant metadata, and it intentionally does not compare ctime/atime or inode numbers. It is a filesystem-fidelity check, not Android boot validation.

The read-only extraction helper uses mount plus cp -a for both ext4 and EROFS. The main gsi-port.yml workflow separately snapshots the post-recipe tree and compares the rebuilt image after a read-only remount. If metadata differs, the image is not published as a successful build.


## Dynamic super image extraction

`tools/super_image_extract.py` extracts logical partitions from raw or Android-sparse `super.img` using AOSP host utilities. It requires `lpdump` and `lpunpack`; sparse inputs also require `simg2img`. Use tools built from a matching AOSP revision. First inspect the selected metadata slot to learn the exact partition names:

```bash
lpdump --slot=0 --json super.img
python3 tools/super_image_extract.py super.img extracted-super --slot 0 --partition system_a --partition vendor_a --partition product_a
```

Use the exact names returned by `lpdump` (for example, A/B metadata may contain `system_a`/ `system_b`; non-A/B metadata may use `system`). This adapter does not infer or rewrite slot suffixes. If no `--partition` is specified, all partitions in the selected metadata slot are extracted. Slot defaults to 0 and is recorded in the report; the adapter does not infer the active device slot. It validates LP JSON metadata, rejects multi-block-device layouts, applies a total-size limit, checks available disk space, stages output privately, verifies each extracted image's exact metadata-declared size, hashes output files, and only then publishes the output directory. It is read-only with respect to the input image. It does not merge `system_ext`, rebuild `super.img`, flash partitions, or prove device bootability.




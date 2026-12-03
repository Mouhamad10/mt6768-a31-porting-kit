# System image extraction and metadata fidelity

tools/system_image_extract.py is a read-only extraction helper for raw ext4 and EROFS images:

- ext4: debugfs -R rdump
- EROFS: root-only read-only loop mount, `cp -a`, and root-directory metadata restoration

It reads only the filesystem magic offsets when classifying an image; it does not load a multi-gigabyte image into memory merely to inspect its header. Android sparse images and compression wrappers must be normalized first. The destination must be empty.

**Important:** EROFS extraction requires root and host-kernel EROFS support. `cp -a` plus root-directory restoration is intended to preserve metadata, but it is not proof by itself. Capability xattrs and SELinux labels must still pass the separate tree metadata audit before a rebuild is trusted.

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

The main gsi-port.yml workflow uses a read-only EROFS mount plus cp -a, verifies the extracted tree against the source mount, then snapshots the post-recipe tree and compares the rebuilt image after a read-only remount. If metadata differs, the image is not published as a successful build.

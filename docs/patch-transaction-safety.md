# Guarded patch transaction and verification

`tools/system_patch.py` is the only supported applier for the repository's guarded text patch schema. It is not a binary patcher.

## Transaction sequence

1. **Preflight:** validate schema, supported operation, safe relative path, no symlink traversal, one operation per file, and exact expected SHA-256 for every target. Every operation is staged before the first write.
2. **Apply:** write through a temporary file and atomic replace. Preserve existing mode, owner/group, xattrs and timestamps. Refuse non-regular files and hard-linked targets rather than silently breaking filesystem relationships.
3. **Post-apply verification:** immediately re-read each changed file and compare its SHA-256 with the staged post-image. If a write or post-check fails, restore already-written files and verify their pre-image hashes.
4. **Rollback manifest:** store exact UTF-8 pre-image text and before/after SHA-256 values.
5. **Independent verification:** verify the current files against the manifest's expected post-image hashes:
   
   ```bash
   python3 tools/system_patch.py verify extracted-system rollback.json
   ```

6. **Rollback:** require every current file to match the expected post-image hash, validate manifest pre-image hashes, restore the original bytes, and verify every restored hash. If a rollback write fails, attempt to restore the post-image state.

## Apply and rollback

```bash
python3 tools/system_patch.py apply extracted-system patch.json --rollback-manifest rollback.json
python3 tools/system_patch.py verify extracted-system rollback.json
python3 tools/system_patch.py rollback extracted-system rollback.json
```

The operation schema remains SHA-locked and limited to `set_property` and unique `replace_exact` UTF-8 text edits. Do not use this tool for ELF, DEX, APK, APEX, boot, vendor binary or filesystem image modifications.

A successful hash verification proves the intended bytes are present; it does not prove Android framework, SELinux, VINTF, HAL, linker or boot compatibility. Those require their subsystem-specific static and target-runtime tests.

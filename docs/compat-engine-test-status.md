# Compatibility engine — implementation and test status

The engine runs 20 stages. **Stage 1 is the only automatic tree modification:** it normalizes/inserts requested LCD density in build.prop files and is intended to be idempotent. Stages 2–20 are evidence/inventory or validation only.

## Audit coverage
2 BPF/network + SELinux policy candidates; 3 APEX inventory; 4 framework/HAL and DEX/JAR inventory; 5 selected properties, platform.xml GIDs, tree size and file count; 6 cross-build.prop consistency; 7 init services; 8 symlinks/writable directories/set-ID; 9 APK/overlay; 10 VINTF; 11 package permissions; 12 firmware/modules; 13 UI assets; 14 duplicate library basenames; 15 config counts; 16 partition layout; 17 SELinux file contexts; 18 linker config; 19 init triggers/imports; 20 XML well-formedness.

## Repack workflow safeguards
- Normalizes supported payload/archive formats and recognizes ext4 or EROFS.
- EROFS input is extracted to a writable tree; unsupported/unrecognized input fails rather than masquerading as a successful port.
- Rebuilds as EROFS or ext4.
- Read-only mounts the output and verifies requested density.
- Compares SHA-256 hashes for regular-file contents and targets of symlinks, detecting missing, extra or changed tree entries.

## Regression test coverage (10 test methods)
Density insertion/idempotence and duplicate normalization; conditional inventories; candidate absence; property conflicts/missing/invalid density; stages 7–15; stages 16–20 nonmutation; and EROFS workflow structure are represented.

**Execution status:** source and test coverage reviewed, but test execution/CI result is not yet confirmed. No actual GSI run, generated image, or on-device boot validation is claimed. Audit candidates are not proof of compatibility; binary/SELinux/APEX/HAL/vendor/boot edits remain evidence-gated.

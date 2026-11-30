# Conditional A31 compatibility engine

Evidence-first system-tree audit for Samsung A31 MT6768. Only Stage 1 modifies the tree automatically; all remaining stages are inventories or validation checks.

1. **Base properties** — normalize requested LCD density in build.prop files (idempotent).
2. **BPF/network** — inventory BPF, netd and connectivity candidates plus SELinux policy.
3. **APEX** — inventory compressed and flat APEX components.
4. **Framework/HAL** — inventory vendor/OEM candidates, DEX/JAR and HAL-like libraries.
5. **Validation summary** — platform.xml GIDs, selected properties, tree size/file count and changes.
6. **Property consistency** — report SDK/release/security patch/VNDK/device/model/fingerprint discrepancies.
7. **Init services** — inventory rc files and service declarations.
8. **Filesystem metadata** — audit dangling symlinks, world-writable directories and set-ID files.
9. **APK/overlay** — inventory package and overlay candidates.
10. **VINTF** — inventory manifest/matrix XML files.
11. **Package permissions** — inventory app/priv-app and permission XML.
12. **Firmware/modules** — inventory firmware and kernel module artifacts in the system tree.
13. **UI assets** — inventory boot animation/font assets.
14. **Libraries** — identify duplicate shared-library basenames (not assumed to be conflicts).
15. **Config surface** — count common configuration file types.
16. **Partition layout** — inventory system/system_ext/product/vendor/odm presence and sizes.
17. **SELinux contexts** — inventory file-context rules.
18. **Linker config** — inventory linker namespace config files.
19. **Init triggers/imports** — inventory init directives.
20. **XML validation** — check up to 2,000 XML files for well-formedness.

The audit stages do not automatically patch ELF/DEX/BPF, SELinux policy, APEX, HAL, vendor or boot files. Candidate detection is not proof of compatibility. Device boot testing remains pending.

# A31 system repair rounds — evidence-gated implementation

This workflow processes an extracted system-side tree. It does not patch /vendor, the boot image, device tree, or the running kernel. The six requested work areas are grouped into three sequential rounds.

## Round 1 — INET repair + linker namespace audit

- INET is the one automatic mutation: find canonical etc/permissions/platform.xml (or system/etc/permissions/platform.xml for a merged tree), validate XML, and ensure android.permission.INTERNET maps to Linux group inet. The operation is idempotent, preserves other XML text, writes atomically, records before/after SHA-256, and saves the original in repair-backups/. Invalid XML or ambiguous blocks are not edited.
- Linker namespaces are parsed and reported. No search path, permitted path, or namespace link is guessed or rewritten. That requires the exact failing library, runtime namespace, target/vendor linker config and linker logs.

## Round 2 — HAL / VINTF / ELF evidence

- Inventory target VINTF HAL declarations, HAL-named shared objects and init service declarations.
- If a vendor tree is later supplied with --vendor-tree, compare its static VINTF entries and HAL-library basename/hash evidence with the system tree.
- Do not copy a vendor HAL into system just because its filename looks relevant. A real HAL repair must prove interface/version/transport, ELF class/machine/DT_NEEDED/symbol requirements, linker namespace visibility, SELinux service/file labels, and matching init registration. The tool intentionally refuses to invent a donor or overwrite libraries.

## Round 3 — APEX/CAPEX + BPF userspace/kernel evidence

- Inventory APEX/CAPEX container members and hashes. Signed payloads are not unpacked/repacked/replaced; changing a signed APEX/CAPEX invalidates its signature/AVB trust chain unless rebuilt and re-signed through the correct platform process.
- Inventory BPF-related .o files and inspect ELF machine metadata. An exact kernel .config may be supplied with --kernel-config; without it, the report explicitly marks kernel compatibility blocked/unknown. A defconfig is not treated as the final built kernel config.
- BPF compatibility additionally depends on the booted kernel verifier features, helper IDs, map types, BTF/CO-RE support, JIT, SELinux and Android bpfloader/libbpf contract. A GSI-only system image cannot change the kernel verifier or kernel BPF implementation.

## Run locally / in CI

```sh
python3 tools/a31_system_repair.py EXTRACTED_SYSTEM_TREE --apply-safe-inet --backup-dir repair-backups --report-dir repair-reports
# Optional, only with matching extracted donor and exact built kernel config:
python3 tools/a31_system_repair.py EXTRACTED_SYSTEM_TREE --vendor-tree EXTRACTED_A31_VENDOR --kernel-config EXACT_BOOTED_KERNEL_CONFIG --report-dir repair-reports
python3 -m unittest discover -s tests -p 'test_a31_system_repair.py' -v
```

The GSI workflow runs the safe INET operation after the existing 20-stage compatibility pass and includes all three JSON reports plus any INET backup in the output artifact. A successful run proves the automation and image rebuild completed; it does not prove HAL/BPF runtime compatibility or a physical A31 boot. Those require matching vendor/kernel evidence and a device boot with logs.

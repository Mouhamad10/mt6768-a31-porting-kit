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

## Verified A31 Lumi vendor donor comparison

The GSI workflow downloads the published A31 SM-A315F Lumi vendor ext4 donor, verifies its compressed SHA-256 before decompression, mounts it read-only, and passes it to round 2. The report compares VINTF package/version/transport/FQName declarations, selected HAL-related ELF headers/SONAME/DT_NEEDED, basename-level dependency presence, and system/vendor linker namespace section inventories. These are static evidence only; no HAL library is copied and unresolved DT_NEEDED basenames do not prove runtime failure because Android linker namespaces and symbol versions still matter.

Donor asset: `vendor_a31_lumi.img.gz`; expected compressed SHA-256: `a4c0fa5756b62c7e4d55940aed2bdf33cd4077dd89c8fbc93b1365b73d0c76df`.

## Small report artifact

The workflow uploads `a31-system-audit-reports` separately from the multi-gigabyte system image. This keeps provenance, the 20-stage compatibility report, APEX audit, and the three repair-round JSON reports independently inspectable without downloading the full image. The report artifact is not a substitute for validating the rebuilt image or booting the device.

## A31 BPF kernel baseline evidence

The linked A31 kernel source branch `A315FXXS5DXB1` is at commit `66a5095b691ea5df4c416eedc6fa11890e6ce622`. Its `build_kernel.sh` explicitly selects `a31_defconfig`, and the source Makefile identifies kernel `4.14.186`. The selected defconfig enables `CONFIG_BPF`, `CONFIG_BPF_SYSCALL`, `CONFIG_BPF_JIT`, `CONFIG_BPF_JIT_ALWAYS_ON`, `CONFIG_CGROUP_BPF`, `CONFIG_NET_CLS_BPF`, `CONFIG_BPF_EVENTS`, and `CONFIG_HAVE_EBPF_JIT`; it disables `CONFIG_NET_ACT_BPF`. `CONFIG_DEBUG_INFO_BTF` is not present in the defconfig.

This is a verified build-input baseline, not the generated `out/.config` and not proof of the config in the kernel currently booted on the phone. The workflow reports it as a reference only. Do not claim full BPF support until the final `.config`, kernel version/build fingerprint, BPF object requirements, helper/map/verifier features and runtime bpfloader logs are matched.

## Dangling ELF symlink handling

The Lumi-vendor comparison encountered a dangling `*.so` symlink in the GSI system tree (`DrmBigdata/lib/arm64/libsec_wvkprov_serverHal.so`). The previous scanner attempted to hash the symlink target and terminated the entire compatibility run. The scanner now records `broken-symlink` plus the literal link target, skips ELF parsing for that entry, and continues collecting the remaining system/vendor evidence. This preserves the original image link and does not delete or repair it. A regression test covers the case.

## Real-GSI parser correction

The first ext4 GSI audit showed AIDL/HIDL HAL package names may be child `<name>` elements and Android BPF programs use `*.bpf` files. The parser now separates manifest HAL declarations from compatibility-matrix requirements and inventories `.bpf` plus `.o` objects with ELF machine/class/section metadata. The earlier zero HAL/BPF counters were parser blind spots, not evidence that those components were absent.

## HAL/VINTF scanner precision update

The HAL comparison now traverses symlinked system/vendor directory trees safely, discovers VINTF XML by parsed HAL declarations rather than filename assumptions, discovers linker configs through symlinked directories, separates ELF basename/SONAME comparison by 32-bit vs 64-bit library roots, and checks DT_NEEDED basename presence against the complete shared-library inventory instead of the HAL-filtered subset. This remains static evidence; it does not prove Android linker namespace loadability or symbol compatibility.

### GSI workflow trigger coverage

Changes to `tools/a31_system_repair.py`, `tools/linker_namespace_audit.py`, or its regression tests now trigger the real GSI workflow, not only unit-test CI. This ensures the updated audit implementation is exercised against the actual system image and A31 Lumi vendor donor.

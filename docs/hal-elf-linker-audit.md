# HAL / ELF / Android Linker audit

This read-only audit connects three evidence sources that the basic system-tree inventory keeps separate:

- ELF dynamic dependencies: SONAME, DT_NEEDED, ELF class, machine, endianness and SHA-256.
- Android linker configuration: namespace properties from `ld.config*.txt` and linker-config JSON files.
- HAL declarations and init wiring: VINTF HAL names/transports/versions/interfaces/instances and init service executable paths.

## Run

System-only inventory (donor-side dependencies remain explicitly unassessed):

```bash
python3 tools/hal_elf_linker_audit.py extracted-system --output hal-elf-linker-audit.json
```

With the matching stock A31 vendor/odm tree:

```bash
python3 tools/hal_elf_linker_audit.py extracted-system --vendor-tree extracted-a31-vendor --output hal-elf-linker-audit.json
```

The optional vendor tree must come from the exact target device/build being evaluated. Do not substitute another MTK device or an A32 donor and call it A31 compatibility.

## Interpretation

- `provider_candidate_found` means a matching SONAME/basename exists in the scanned inventory. It does not prove that Android linker namespaces expose it to the requester.
- `abi_mismatch_candidate` records a concrete ELF machine/class/endianness mismatch between requester and candidate provider.
- `unresolved_in_scanned_trees` means no provider was found in the trees supplied; check completeness, APEX contents, partition mounts and linker paths before treating it as a defect.
- `not_assessed_without_vendor_tree` is deliberate: a system-only GSI cannot establish whether a dependency is satisfied by the device's vendor partition.
- Linker namespace settings are extracted as evidence, not interpreted as a complete runtime namespace graph. Symbol/version-script compatibility, relocation, SELinux access, VINTF device matching, servicemanager registration and successful HAL startup still require target-runtime logs/tests.
- HAL manifest declarations and init service commands are inventories, not proof that the corresponding service starts.
- No library, manifest, init script, linker config or partition content is modified.

The tool is designed to prevent unsafe “copy missing .so” guesses. Every future library addition must cite the requester path, exact DT_NEEDED name, candidate provider path, ABI evidence, namespace visibility, SHA-256 and a target boot/service validation.

## Integrated A31 reference vendor

The GSI workflow additionally downloads the published SM-A315G Lumi comparison vendor and verifies both transfer and decompressed-image SHA-256 before mounting it read-only with `ro,noload`:

- Release: `Mouhamad10/oneos-a31`, `vendor-lumi-ext4-v1`
- Model/SoC: SM-A315G / MT6768
- Compressed SHA-256: `a4c0fa5756b62c7e4d55940aed2bdf33cd4077dd89c8fbc93b1365b73d0c76df`
- Raw image SHA-256: `5b04a1d931a461ed946fa07e6f7aef771f127253b629ce499dfe92883b267ef0`

When verification and mount succeed, the workflow passes `--vendor-tree vendor-root` and records cross-partition dependency candidates. If download, hash verification, decompression or read-only mount fails, it records the reason and runs the system-only audit; vendor dependencies remain explicitly unassessed. The mounted image is never modified.

This is an SM-A315G comparison donor, not the exact SM-A315F target vendor. The workflow must pass `--vendor-role comparison-only` and record `SM-A315G/A315GXXU5DXJ1`; it cannot certify SM-A315F compatibility or authorize an A315F vendor patch. Obtain the exact A315FXXS5DXB1 vendor/ODM artifacts and hashes before making a final target-specific compatibility decision.


## APEX provider coverage

The audit can mount flat APEX payload images read-only with --scan-apex-payloads. ELF SONAME/DT_NEEDED providers inside APEX payloads are then included in dependency resolution; this prevents ordinary APEX-resident libraries (runtime, ICU, stats and tethering libraries) from being falsely reported as absent from System/Vendor trees. Each payload is unmounted after scanning. This remains static evidence and does not emulate linker namespaces or prove runtime loading.


When the supplied vendor is a donor rather than the exact target firmware, pass `--vendor-role comparison-only` and `--vendor-identity`. The JSON report then explicitly sets `vendor_tree_is_target_match` to false. The Lumi A315G/A315GXXU5DXJ1 image is labelled comparison-only for the SM-A315F/A315FXXS5DXB1 target.

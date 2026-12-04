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

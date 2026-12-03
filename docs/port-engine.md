# Evidence-driven Port Engine

The Port Engine reads a boot log and the signature database, emits structured diagnoses/correlations, and can generate **guarded text/property proposals** from an explicitly authored recipe file.

    python3 tools/port_engine.py boot.log --report triage.json
    python3 tools/port_engine.py boot.log --tree extracted_system --recipes approved-recipes.json --report triage.json --patch proposed.json
    python3 tools/port_engine.py boot.log --tree extracted_system --recipes approved-recipes.json --apply --rollback-manifest rollback.json
    python3 tools/system_patch.py rollback extracted_system rollback.json

By default, the engine also loads gsi/patch_knowledge.json. When boot signatures match a historical entry, the report includes an advisory candidate with its source, conditions, required evidence and validation steps. These matches are **review-only** and never become patch operations. Use --knowledge-base PATH to select another validated database. The report also embeds the selected A31 device profile from gsi/target_profiles.json; use --target-profiles PATH to select another profile set.

The current database contains 59 historical records from the supplied Claude patch notes. Most are conditional, ROM-specific or tied to the SM-A315G source variant. Binary offsets are manual-only because the notes do not provide complete file SHA-256 and ELF build-id identities. The database also records unresolved conflicts in partition capacity and Android API ceiling. It must not be treated as a universal recipe list.

## Guarded recipes

Recipes are user/maintainer-authored, not synthesized guesses. Each recipe must identify a signature, a relative target path, property key/value or exact text block, and exact expected SHA-256 of the target file. The engine rejects path escapes, absent files, stale hashes and unsupported operations.

Supported operations are currently:
- set_property
- replace_exact for a unique literal block in a UTF-8 file

The engine does not automatically parse or patch ELF, BPF, APEX, DEX, SELinux policy, init semantics, VINTF or vendor HAL files. Findings in those areas remain diagnosis/plan inputs until subsystem-specific validators and patchers exist.

## Patch writer safety

tools/system_patch.py writes staged temporary files and preserves mode, numeric ownership, readable xattrs and timestamps. It refuses to replace non-regular files or break hard-link relationships. Apply operations are hash-guarded and have a rollback manifest. If the host filesystem cannot preserve the original metadata, the operation fails closed rather than silently changing it.

These controls reduce filesystem damage; they do not prove that a proposed change is correct for every ROM or that Android will boot. Review proposals and verification output before applying.

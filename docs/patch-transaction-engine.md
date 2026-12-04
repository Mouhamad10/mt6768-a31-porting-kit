# Guarded patch transactions

`tools/patch_transaction.py` is the mutation layer for future A31/GSI repairs.
It deliberately does not decide *which* Android changes are correct. The
compatibility analyzer must first establish the exact target file, source
evidence, precondition hash, and postcondition.

## Safety contract

- Dry-run is the default. `--apply` is mandatory for writes.
- Every source or modified target requires an exact SHA-256 precondition.
- Paths are relative to explicit source/target roots; traversal and symlinks
  are rejected.
- `replace_text` requires an exact old string and exact expected match count.
  Binary/ELF/DEX/BPF modifications are not supported by this text operation.
- `copy` refuses an existing destination. `delete` is allowed only with the
  exact target hash and stores a backup.
- Writes use a temporary file and atomic rename. Original metadata is copied
  for replacements; backups are retained outside the image tree.
- Each applied transaction emits a JSON report. Rollback validates every
  affected target and every backup before restoring anything; it refuses to
  overwrite a file that changed after the transaction.
- A failed postcondition triggers rollback of all recorded mutations.

## Plan format

All paths below are relative to the corresponding root. A plan contains
`schema_version: 1` and a non-empty `operations` array.

```json
{
  "schema_version": 1,
  "operations": [
    {
      "action": "replace_text",
      "target": "etc/example.conf",
      "expected_sha256": "<64-hex SHA-256 of the original file>",
      "old_text": "old exact value",
      "new_text": "new exact value",
      "expected_matches": 1
    },
    {
      "action": "copy",
      "source": "etc/donor.xml",
      "target": "etc/target.xml",
      "source_sha256": "<64-hex SHA-256 of the donor>"
    },
    {
      "action": "delete",
      "target": "etc/obsolete.conf",
      "expected_sha256": "<64-hex SHA-256 of the original file>"
    }
  ]
}
```

The example is a schema illustration, not an A31 patch recommendation. Never
fill its hashes with guessed values.

## Commands

```sh
python3 tools/patch_transaction.py run \
  --plan patch-plan.json \
  --source-root donor-tree \
  --target-root extracted-system \
  --report transaction-report.json \
  --backup-dir transaction-backups

# Only after reviewing the dry-run report:
python3 tools/patch_transaction.py run \
  --plan patch-plan.json \
  --source-root donor-tree \
  --target-root extracted-system \
  --report transaction-report.json \
  --backup-dir transaction-backups --apply

python3 tools/patch_transaction.py rollback \
  --report transaction-report.json \
  --target-root extracted-system \
  --backup-dir transaction-backups
```

The engine does not make a ROM bootable by itself. SELinux CIL, VINTF,
fstab/LP topology, HAL ABI, ELF relocations, DEX semantics, BPF verifier
behavior, APEX signatures, and kernel syscall semantics require subsystem-
specific analyzers and validation before a transaction plan is generated.

# A31 compressed APEX compatibility repair

The One UI 9.5 input contains compressed APEX containers named with the
_compressed.apex suffix. The A31 porting reference records that this device's
APEX activation path should use flat .apex payloads rather than compressed
containers.

tools/apex_flatten.py performs a guarded System-tree transaction:
- Finds only .capex and *_compressed.apex candidates.
- Requires an embedded original_apex member.
- Validates the embedded APEX ZIP, required manifest/payload/public-key members,
  and ZIP CRCs.
- Preflights every candidate and refuses output-name collisions before writes.
- On --apply, saves byte-exact backups, atomically writes the flat .apex,
  verifies SHA-256, and then removes the compressed container.
- Rolls back touched paths if any write or post-write verification fails.

Dry-run is the default. The GSI workflow explicitly opts into --apply and
uploads apex-flatten-report.json. No donor APEX is copied, no Vendor files are
changed, and no VNDK versions are replaced.

The DEX audit is corrected for DEX 041: versions 039/040 use a 0x70-byte
header, while 041 uses 0x78. This fixes a false invalid classification; it does
not alter any framework JAR or DEX binary.

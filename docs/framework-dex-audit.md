# Framework / DEX / ART audit (Stage 4)

Run against an extracted system tree:

```bash
python3 tools/framework_dex_audit.py system-tree --output framework-dex-audit.json
python3 -m unittest discover -s tools/tests -p 'test_framework_dex_audit.py' -v
```

The audit is read-only. It inventories framework JARs, standalone DEX files, DEX entries inside JAR/APK/ZIP containers, ART-related ODEX/VDEX/OAT/ART files, and explicit system/system_ext framework-JAR references found in bounded text configuration files.

For each DEX payload it validates the magic/version, 0x70-byte header, endian tag, declared file size, Adler-32 checksum and SHA-1 signature. ZIP CRC errors and malformed archives are reported. The report includes SHA-256 for each DEX payload and explicit scan limits.

Important interpretation boundaries:

- A valid DEX header and checksums prove structural integrity only. They do not prove class/API compatibility, verifier acceptance on the target ART, hidden-API compatibility, framework bootclasspath correctness, or successful Zygote startup.
- ODEX/VDEX/OAT/ART files are inventoried by path, size and magic only. Their ART version, ISA, boot-image dependency and profile compatibility require matching platform tools and target runtime evidence; this tool does not deoptimize, rewrite or delete them.
- A bootclasspath reference is a textual candidate, not proof that ART loads that JAR.
- The tool does not patch DEX, smali, framework JARs, APKs, boot images or vendor files. Historical SM-A315G binary/DEX patches are not auto-reused on SM-A315F.
- Any future patch must be tied to exact source SHA-256, Android build/API, ART version, DEX version, class/method signature and a reproducible validation/rollback path.

The tool exits non-zero when malformed DEX or archive errors are found; a clean result is labelled `static-audit`, never “boot compatible”.

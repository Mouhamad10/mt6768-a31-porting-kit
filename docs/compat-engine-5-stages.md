# Conditional A31 compatibility engine

Conservative, evidence-gated stages; only safe/idempotent property changes are automated so far.

1. **Baseline properties** — inject/update LCD density only in discovered build.prop.
2. **BPF/network audit** — inventory netbpfload, netd objects and tethering libraries; binary patches require ELF/ROM validation.
3. **APEX audit** — detect CAPEX/compressed APEX; matching-version extraction/replacement is review-gated.
4. **Framework/HAL audit** — inventory likely vendor-specific framework files. System-image-only workflow cannot change vendor or boot.
5. **Validation** — inventory platform.xml GIDs and tree size, emit JSON report.
6. **Property consistency** — compare selected SDK, release, security patch, VNDK, device/model and fingerprint values across build.prop files; report conflicts without changing them.

Stages report not-applicable when evidence is absent. The tool deliberately avoids universal binary offsets or blindly applying patches from a different ROM.

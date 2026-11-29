# Compatibility engine — implementation notes and test coverage

This engine is **conditional and evidence-first** for the A31 system-image workflow.

## Automated action
- Stage 1 safely updates/inserts the requested `ro.sf.lcd_density` property in discovered build.prop files. It is idempotent and updates an existing value instead of duplicating it.

## Conditional audits (no speculative binary changes)
- Stage 2 inventories BPF/network loader, netd, connectivity candidates and SELinux policy inputs.
- Stage 3 inventories compressed and flat APEX files.
- Stage 4 inventories OEM/framework names, DEX/JAR files and HAL-ish shared libraries.
- Stage 5 extracts platform.xml group names, selected system properties, file count, byte size and changes.

Stage 6 compares core version/device properties across build.prop files and flags mismatches for review.\n\nThese audits deliberately do not automatically alter ELF, DEX, BPF maps/programs, SELinux policy, APEX payloads or vendor/boot partitions. Such changes require matching source/version, dependency, ABI, policy and boot-log evidence. The target output remains a system image.

## Workflow permission correction
The mounted ext4 system tree is mounted through sudo and is root-owned. The compatibility engine now runs with elevated permissions in the workflow to ensure its density edit can write to the mounted tree. The report is returned to the runner user's ownership afterwards.

## Regression tests
Six isolated tests are present and intended to cover:
1. Density insertion and idempotence plus six-stage report shape.
2. Updating an existing density without duplicate keys.
3. Conditional BPF/APEX detection, XML GID parsing and selected property extraction.
4. Candidate absence correctly produces not-applicable statuses.
5. Cross-partition SDK conflict detection.\n6. Invalid density rejection before tree modification.

**Execution status:** the six tests have not yet been directly run and verified in CI or a local execution session. Existing unrelated repository Actions successes are not proof of these tests. This is not a real GSI run, image repack, or device boot test.

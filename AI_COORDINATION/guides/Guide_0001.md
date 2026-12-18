# Guide 0001 — Work handoff, 2026-12-13 UTC

Author: ChatGPT implementation/review session
Branch: a31-6.6-bringup
Prior Work checkpoint: d71f12c00ef28d496637e0710c110837ec7411c5
Status: IN_PROGRESS — CI verification pending

## Evidence
- Run #108 (49094529326) succeeded; unsigned SM-A315F boot-v2 candidate report is reports/a31-6.6-run108-boot-candidate.json. Physical boot untested; not a flashable release.
- #109 (49116789773) failed before DT compilation at source materialization; branch tip differed from locked revision. Earlier 31 unit tests passed.
- User supplied exact stock and working boot donors; SHA256 verified locally against Work records:
  - stock: af9ef4265e3d15bb0cc3ff8c0b968eeb6da0253db305e37908aa649cfba176f1
  - working: 015e1261036d62db53c3544541b795d30e0ecc20cb80e9998ca5dfd5bc15c7be
  Binaries not published. The user-provided transcript is not stored in GitHub.

## New changes
- f223a9c573aaa6421b7842989275779fc3f4b66a: fetch exact locked Git revisions, detached checkout and strict HEAD verification. No source lock changes.
- 43417cf5f65004a1d09878de809b634df5e18b92: local Git fixture regression test for branch tip movement.
- #110 (49119681876) in progress and #111 (49119706599) queued at last observation. Do not mark successful until completed.

## Next actions
1. Check latest HEAD and #111 job logs; diagnose any inability to fetch a pinned SHA without replacing it with a moving tip. Confirm actual sources and artifact config.
2. Verify early-log overlay compilation and resolved reserved-memory ranges, including overlap with existing DT reservations, address/size cells, pstore config and actual A31/LK evidence. Keep ramoops runtime unverified; previous cmdline experiment was reported to cause bootloop.
3. Audit essential clock, regulator, pinctrl and storage providers against pinned driver/config availability, not merely resolved phandles. Verify ramdisk/module loading compatibility with the new kernel.
4. Produce a reproducible, bounded test candidate only after required gates pass. Preserve stock reference and recovery path; no automatic flashing, no claim of physical boot.
5. Track legacy feature parity (including RTL8187 and RTL8822BU hardware support) separately from critical first-boot work. Keep A31 only and GSI system-only independent.

## Coordination
Continue from actual latest verified commit/run; avoid concurrent edits and stale SHA writes. Append a new numbered Guide with changed files, actual results, evidence, blockers and next checkpoint. Never record a pending run as successful.

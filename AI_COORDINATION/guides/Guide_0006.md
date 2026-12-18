# Guide 0006 — Verified #112/#113 and provider inventory regression tests
Previous: Guide_0005.md

## Evidence
- #112 (49120271119) and #113 (49120464142) completed successfully.
- Downloaded #112 inventory 16679164423 and independently verified SHA256 eb526ed273c51f9f4e78804a56819b4d6672adb323511c5b9ef0c60aa2ffdbdc. Actual overlap JSON: ready=true, no missing targets or overlaps, seven fixed reservations. Six dynamic/no-reg nodes remain outside this check: ssmr-reserved-cma_memory, reserve-memory-sspm_share, reserve-memory-scp_share, ion-carveout-heap, consys-reserve-memory, wifi-reserve-memory. Runtime safety remains unverified.
- #115 provider inventory step passed, but its running job log download returned 404; do not assume the binding results until the report is accessible. #114 and #115 full builds still pending at inspection.

## New commits
- 0e9e046107309bc70c77c29ef0d5de62552539c2: four regression tests for provider source inventory, including real local Git fixture, exact matching, object rules, missing match, Git error and failed DT audit. All four passed in a local fixture using the current provider script. Remote execution not yet verified; discovery glob includes the test in the next preflight.
- c7d5d4730848748e79072f4898523286de18d609: record successful #112 and #113 with artifacts in the main CI history.

## Resume
Do not launch duplicate full builds solely for documentation or a fixture already tested locally. Retrieve the #114 final config and #115 actual provider report when available. Then review exact binding and Kbuild/Kconfig dependencies, and select the smallest evidence-supported compile probe. No physical boot or new boot candidate was produced. No A41/GSI changes.

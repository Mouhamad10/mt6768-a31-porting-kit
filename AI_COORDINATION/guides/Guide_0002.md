# Guide 0002 — Source recovery and early-log memory validation
Previous: Guide_0001.md
Scope: A31 Linux 6.6 only. No GSI or A41 changes.

## Observed CI
Runs #110 (49119681876) and #111 (49119706599) both completed pinned source materialization successfully. In #111 the Kbuild DTB, PMIC overlay, storage overlay, early-log overlay and preliminary S2MU106/MUIC compilation steps passed. Both full GKI Image builds were still in progress at inspection. Do not claim complete success or physical boot.

## New work
- 2cd8effac1f1e7f546c0a52b636e10593184391d: fixed reserved-memory range audit.
- 1f9e8b53439fdda6a5077b99a8e8c6a1a7b3654d: tests covering range decoding, adjacency, overlaps, and malformed cells.
- f49bf3278d815f156a27240f733e793750c31c7d: wire audit into preflight immediately after the early-log overlay composition. CI run not yet listed at last check.
The audit rejects missing active target nodes and fixed sibling range conflicts involving early-log nodes. It does not certify runtime memory safety, dynamic allocations or FDT header reservations.

## Next checkpoint
Read the latest HEAD and workflow job statuses. Verify the new unit tests and overlap report. If a real overlap is found, compare it with the A31 donor evidence and correct only the verified conflict, never simply suppress the gate. Continue checking FDT header reservations and boot-time memory allocations before any test candidate is considered. Preserve the last successful source locks. The separately materialized S2MU106 donor still uses a moving branch clone and strict SHA check; consider immutable commit fetch with sparse checkout to avoid the same reproducibility failure. Do not claim an A31 boot until actual device testing.

## Ownership
No stock or working boot binaries uploaded. No flashing performed.

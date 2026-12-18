# Guide 0003 — Fixed reservation gate and donor reproducibility
Previous: Guide_0002.md

## Verified
- #112 (49120271119) passed the inventory tests, pinned source materialization, Kbuild DTB/DTBO composition, PMIC/storage/early-log steps including the new fixed reserved-memory overlap gate. It reached full GKI Image compilation. This is static validation only.
- #110 (49119681876) and #111 (49119706599) were also still compiling the full Image at the latest inspection.
- ELF audit #2547 completed successfully.

## Implementation
- fab848ccd9562ef1383ac62e765b63b27e0b51c3: change the independent S2MU106 donor checkout from a moving default branch to an exact fetch of its existing pinned revision 652449d2c4e9e18ec41a3c4277ab8b2230534878. Keep sparse paths and strict SHA verification. No donor version change.
- Tested the same sparse-fetch sequence locally against a Git fixture whose branch advanced after the pinned commit; the historical payload and sparse exclusion were correct.
- Remote CI for the new commit had not appeared at the last inspection. Do not count it as a success.

## Resume
Avoid launching redundant full builds while the current ones compile. Inspect the latest run and artifact contents, then address any real failures. Next substantive work: compare essential MT6768 clock/regulator/pinctrl provider bindings and compiled configs, audit ramdisk and module load requirements, and extend memory validation to FDT header reservations where supported by verified donor evidence. Keep runtime/physical boot unverified. Do not modify charging limits or publish a flashable release based solely on static gates.

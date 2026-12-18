# Guide 0028 — A315F fixed memory and private boot round trip

17 December 2026 · [Previous](Guide_0027.md) · [ecb4cd972f5a355be21c62da3842c7cb194e4bad](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/ecb4cd972f5a355be21c62da3842c7cb194e4bad) · [Preflight #145](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/50006635144)

One implementation authored and pushed, one accepted for fixed memory only, zero pending or failed CI changes this interval. Strict total 15/20. Boot readiness remains blocked.

Verified [bundle 17095745925](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/50006635144/artifacts/17095745925) against sha256:6c2fb729aaadb65c5d08070909805300c1ec27a67b3bc8c1ee070829dae659bf and SHA256SUMS. Local tests rejected repeat insertion and wrong board. The reserved DTB matched local generation byte for byte and its CCCI properties matched the stock DT. Fixed region 0x4ae3e000 length 0x1c2000 restored without other parsed changes.

Private reproduction with the pinned stock image and extracted bundle:

```sh
python3 tools/a31_66_repack_boot.py --stock-boot "$STOCK" --image "$BUNDLE/Image" --dtb "$BUNDLE/dt/mt6768-a315f-reserved.dtb" --out offline.img --report offline.json
```

Two builds with identical inputs matched. SHA256 810c6076605a9463af52672590321e8ec3a8535a79b2adcd646b83ab7c327271, 33554432 bytes. Re-extracted Image and DTB matched inputs. Original compressed ramdisk unchanged, ARM64 init and pinned stock fstab found with AVB flags. No signing or AVB verification claimed. No donor data published.

The default OF root population path in #144 disassembly passes null parent and auxiliary data, consistent with the opt-in naming path. Actual by-name links remain untested. Fixed ranges were disjoint at header addresses. Stock load address 0x40080000 with text_offset 0 fails the 2 MiB alignment test. Next establish actual bootloader placement or validate a source-level compatible layout before testing. Header hint alone does not establish relocation. Dynamic reservations and physical operation remain unverified.

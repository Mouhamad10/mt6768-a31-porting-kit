# Guide 0019 — CMDQ diagnostic MODPOST

Previous [Guide 0018](Guide_0018.md). December 17, 2026. Strict count 7/20 unchanged. Three CI repair commits this interval, two failed runs and one diagnostic pass. Zero newly accepted device implementations.

- 67b890a9 [49895243086](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49895243086) failed on missing iommu_debug.mod after native IOMMU parent resolution.
- f496398b [49951483187](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49951483187) requested Kbuild member lists but standalone Makefile.build lacked AWK.
- 5f446f8b [49951872143](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49951872143) generated lists but MODPOST missed cross-module exports. The SMI object contained native export records.
- [96eba088](https://github.com/Mouhamad10/mt6768-a31-porting-kit/commit/96eba08862f58f6392f20e1a2a0533356721010c) [49952319171](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49952319171) enabled module export processing and external mode with version checks, requiring five representative symbols exactly once. Six module objects, generated .mod.c checks and 344 symbol rows. [Artifact 17070795930](https://github.com/Mouhamad10/mt6768-a31-porting-kit/actions/runs/49952319171/artifacts/17070795930) externally verified against sha256:3d2b17494d6f221e766b0cd66f30d836c95840170dca9fa607f9c3d9610a5c09 and every internal checksum. Empty modpost diagnostic log.

Next generate Module.symvers from the same kernel build, link all six modules through Kbuild and verify CRCs, dependencies and cumulative preflight. No hardware claim.

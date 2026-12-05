# Exact SM-A315F vendor provenance

## Target baseline

The active repository target is SM-A315F, stock Android 12 firmware:

- PDA/AP: A315FXXS5DXB1
- CSC: A315FOJM5DXB1 (ILP — Lebanon)
- Android: 12
- Build date: 2024-02-05
- Security patch: 2024-02-01
- Full firmware package MD5 reported by the firmware index: 6de910d71273117c7b86e83d31af46ec
- AP archive listed size: 4.78 GB

Source record: https://www.samfw.com/firmware/SM-A315F/ILP/A315FXXS5DXB1

The source page identifies the package as SM-A315F / ILP and lists the AP and CSC versions above. It is a third-party firmware index pointing to Samsung firmware distribution, not a direct Samsung support page.

## Existing Lumi donor is not the target

The GitHub release asset vendor-lumi-ext4-v1 is the SM-A315G comparison donor:

- Firmware: A315GXXU5DXJ1
- Fingerprint: samsung/a31nsxx/a31:12/SP1A.210812.016/A315GXXU5DXJ1:user/release-keys
- Compressed SHA-256: a4c0fa5756b62c7e4d55940aed2bdf33cd4077dd89c8fbc93b1365b73d0c76df
- Raw SHA-256: 5b04a1d931a461ed946fa07e6f7aef771f127253b629ce499dfe92883b267ef0

The workflow marks this image comparison-only. It must not be presented or flashed as an exact SM-A315F vendor.

## Required target extraction

Before declaring System/Vendor pair compatibility, obtain the exact A315FXXS5DXB1 AP package and extract at minimum:

- vendor image
- odm image
- vendor_dlkm image, if present
- odm_dlkm image, if present
- super metadata / partition table evidence
- fstab, VINTF manifests, SELinux CIL/version files, vendor build properties

Record the source package hash, extracted partition hashes, model/fingerprint properties and partition filesystem types. Only then can vendor-specific HAL, VINTF, property-context, fstab, GID and ELF provider patches be selected. Never promote an A315G-only observation into an A315F patch without matching file/ABI/build evidence.

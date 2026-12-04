# SELinux nlmsg xperm compatibility on the A31 4.14 kernel

## Finding from the One UI 9.5 audit

The One UI 9.5 system-image build completed in GitHub Actions run **47299303600**. It produced an EROFS `system.img` using LZ4HC level 12 (4,556,623,872 bytes; SHA-256 `aa7770b32064c8f9afe2478fff791ff8287571faa1416d8e002711712b941409`). The build's hash-gated `wvkprov` property-context repair passed its post-audit. This is a host-side build result, not a device boot result.

The subsequent vendor/system audit run **47302967278** completed its job, but its split-policy compile report was **FAIL_ASSUMED_POLICY_VERSION**. The report used an explicit fallback policy version 31 because no `kernel-sepolicy-version` was found in the scanned VINTF XML. The installed Ubuntu `secilc` stopped while parsing `system/etc/selinux/plat_sepolicy.cil`:

```text
Unknown permissionx kind, nlmsg. Must be "ioctl"
Bad permissionx content ... plat_sepolicy.cil:16415
Bad allowx rule ... plat_sepolicy.cil:16415
Failed to build AST
```

The source annotation points to `system/sepolicy/private/app_neverallows.te:150`. This is not a missing 31.0 mapping: the audited system contains `system/etc/selinux/mapping/31.0.cil`, and the vendor declares `plat_sepolicy_vers.txt = 31.0`.

## Why this matters to this kernel

The SELinux netlink extended-permission kind `nlmsg` is a newer kernel feature. Upstream Linux added netlink xperm support in **6.13**, with the `netlink_xperm` policy capability. It is distinct from the older `ioctl` extended-permission support.

The inspected A31 source reference is:

- Repository: `Mouhamad10/SM-A315F`
- Branch: `A315FXXS5DXB1`
- Recorded source commit: `7094c6dc05cfe30576d0f01bf0109bcc1c369ed5`
- `security/selinux/ss/services.c` contains the ioctl xperm path but no `AVTAB_XPERMS_NLMSG` handling.
- `security/selinux/nlmsgtab.c` retains the legacy netlink-message-to-permission mapping.
- The inspected `policydb.h`, `services.c`, `nlmsgtab.c` and `security.h` do not declare `netlink_xperm` / `AVTAB_XPERMS_NLMSG`.

This is evidence that the referenced 4.14.186 kernel source does not implement upstream netlink xperms. A downstream kernel could theoretically carry a backport; any override must be backed by the exact source used to build the flashed kernel.

## Important upstream compatibility precedent

AOSP's SELinux policy migration for netlink xperms explicitly retains legacy permissions for kernels **before 6.13** while adding `nlmsg` extended permissions for newer kernels. For example, AOSP's `hal_nlinterceptor` policy keeps `nlmsg_readpriv` and `nlmsg_write` for old kernels and uses `nlmsg` for new kernels. The same change updates `app_neverallows.te` to use `neverallowxperm ... nlmsg`.

That means the correct compatibility work is **not** to delete every line containing `nlmsg`. The policy contains different rule classes:

- `allowxperm` — runtime allow rules;
- `neverallowxperm` — compile-time policy assertions;
- `auditallowxperm` / `dontauditxperm` — audit behavior;
- `permissionx` declarations and the `netlink_xperm` policy capability.

Some domains already have old-kernel fallback permissions; others need their exact legacy semantics checked against the target kernel's `nlmsgtab.c`. A broad text deletion could silently weaken restrictions or break network services.

## Tooling added

`tools/sepolicy_nlmsg_compat_audit.py` is a **read-only** CIL scanner. It records every `nlmsg` occurrence with file, line, context and SHA-256; detects `policycap netlink_xperm`; and compares the findings with the selected target-kernel capability. It never edits policy.

The vendor audit workflow now runs this scanner against the extracted One UI system and Lumi vendor trees, using the inspected A31 kernel source as the no-`nlmsg_xperm` evidence. The report is uploaded with the other forensic artifacts.

## Required next repair stage

1. Enumerate all `nlmsg` CIL constructs and classify them by rule type and socket class.
2. Resolve each symbolic netlink message (for example, `RTM_GETLINK`, `RTM_GETNEIGH`) against the exact legacy mapping in the target kernel's `security/selinux/nlmsgtab.c`.
3. Preserve existing legacy allow/neverallow fallback rules. Translate only rules whose legacy equivalent is proven; do not apply blanket deletions.
4. Build a compatibility CIL in a separate staging tree, preserving the original image and recording source/output hashes.
5. Compile with an AOSP-compatible `libsepol/secilc` build at the target policy version (no higher than the kernel's supported maximum), then inspect the resulting policy and verify it can be loaded by the exact target kernel.
6. Keep the transformation gated and reversible. No physical boot, networking, tethering or device runtime validation is claimed until performed.

The separate older log message `policy version 29 does not support ioctl extendedpermissions` is a different failure class: ioctl xperms require policy version 30 or newer. Do not conflate that message with the newer `nlmsg` feature.

## References

- Linux SELinux netlink xperm support: upstream kernel change introducing `netlink_xperm` and `nlmsg` extended permissions (kernel 6.13).
- AOSP `system/sepolicy` change `dd25127cc939a280a70091701691141a9aab584d`: retains pre-6.13 fallback permissions while adding new-kernel `nlmsg` rules.
- AOSP `external/selinux` change `ba7945a250c0794837f94ee1fb124426166bbc6e`: adds libsepol support for `nlmsg` xperms.

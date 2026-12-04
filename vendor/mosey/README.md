# Mosey VINTF compatibility stub

This directory contains the device-side VINTF fragment needed to satisfy the SDK 37 framework matrix entry:

`com.google.android.moseyservice / IMoseyService / default`.

The fragment is installed in the A315F Vendor image at:

`/vendor/etc/vintf/manifest/manifest_mosey.xml`

**Important limitation:** this is a declaration-only boot-compatibility stub. It does not include `mosey_server`, a Binder runtime implementation, `libmosey_daemon_ffi.so`, MoseyApp, AWDL, or a Wonder/MTK Wi-Fi backend. It can make the static VINTF matrix inventory report the HAL as declared, but it does not make `service check com.google.android.moseyservice.IMoseyService/default` succeed at runtime. Quick Share/AirDrop Mosey functionality is not provided.

A real implementation requires an exact SDK 37 AIDL contract and a working MT6768 radio backend. The publicly found Pixel namespace Rust source is incomplete and has no declared license; Qualcomm S24 donor binaries are not a valid A315F MTK drop-in. See [Mosey source investigation](../../docs/mosey-hal-source-gap.md).

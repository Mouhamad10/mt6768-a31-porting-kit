# Mosey HAL source integration — exact interface required

## Required by the current SDK 37 product matrix

The framework product compatibility matrix requires this exact AIDL HAL:

- package: `com.google.android.moseyservice`
- interface: `IMoseyService`
- instance: `default`
- service name: `com.google.android.moseyservice.IMoseyService/default`

A Vendor implementation must implement this exact AIDL contract and register that exact service instance. A manifest-only declaration is not an implementation, and a generic Binder process that returns UNKNOWN_TRANSACTION is not a functional HAL.

## Public Mosey/Quick Share project is a different interface

The publicly indexed `thelok1s/mosey-extended` project documents a Pixel 10 `mosey_server` binary that registers:

`com.google.pixel.service.IService/default`

That is not the matrix-required `com.google.android.moseyservice.IMoseyService/default`. The project also says the native server binary is sourced separately from a Pixel 10 Vendor image; it does not provide the matching AIDL source implementation. Therefore it must not be copied into A315F Vendor as if it implemented the required HAL.

The public project's own notes describe its virtual `wonder` PHY as satisfying the NL80211 initialization path only; on non-BCM devices it does not provide real 802.11 frame I/O. That is a separate Quick Share/AirDrop feature stack, not proof of this VINTF requirement.

Reference: https://github.com/thelok1s/mosey-extended

## What is needed for a correct Vendor-only implementation

Obtain one of the following from the exact SDK 37 donor build:

1. The actual AIDL interface source (all `.aidl` files plus `aidl_interface` metadata and version/hash), its implementation source, and its Android.bp/Android.mk build definitions; or
2. A donor Vendor payload containing the matching service binary, matching VINTF fragment, init rc, service contexts, file contexts and compiled policy.

Then validate:
- ELF ABI (AArch64), DT_NEEDED, symbol versions and linker namespace visibility against this A315F Vendor and the GSI runtime;
- exact Binder service descriptor and instance;
- service startup ordering and init interface declarations;
- SELinux type declarations and service_manager permissions;
- VINTF HAL declaration/version stability;
- runtime registration and client transaction behavior.

Do not add a fake `IMoseyService/default` manifest entry or a no-op Binder stub as a substitute. It could make a static matrix comparison appear green while the framework client still fails at runtime. This file records a source-acquisition blocker, not a successful integration.

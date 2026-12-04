#!/usr/bin/env bash
# Add the SDK 37 Mosey device-manifest declaration to an A315F Vendor image.
# This is deliberately a VINTF compatibility stub only: it does not add a
# runtime mosey_server binary or claim that the Binder service is implemented.
set -euo pipefail

IMG="${1:-}"
[ -n "$IMG" ] && [ -f "$IMG" ] || { echo "usage: $0 <patched-vendor.img>"; exit 1; }
[ "$(id -u)" = "0" ] || { echo "must run as root"; exit 1; }
command -v setfattr >/dev/null 2>&1 || { echo "setfattr is required (package: attr)"; exit 1; }

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/vendor/mosey/manifest_mosey.xml"
[ -s "$SRC" ] || { echo "missing source manifest: $SRC"; exit 1; }

OUT="$(dirname "$IMG")/vendor-mosey-vintf.img"
REPORT="$(dirname "$IMG")/mosey-vintf-stub-report.txt"
MNT="$(mktemp -d)"
cleanup() { umount "$MNT" 2>/dev/null || true; rmdir "$MNT" 2>/dev/null || true; }
trap cleanup EXIT

cp "$IMG" "$OUT"
truncate -s "+64M" "$OUT"
resize2fs "$OUT"
e2fsck -y -f -E unshare_blocks "$OUT" || e2fsck -y -f "$OUT"

mount -o loop,rw "$OUT" "$MNT"
mkdir -p "$MNT/etc/vintf/manifest"
TARGET="$MNT/etc/vintf/manifest/manifest_mosey.xml"
if [ -e "$TARGET" ]; then
  if ! cmp -s "$SRC" "$TARGET"; then
    echo "refusing to overwrite a different existing Mosey manifest"
    exit 1
  fi
else
  install -o 0 -g 0 -m 0644 "$SRC" "$TARGET"
fi
setfattr -n security.selinux -v 'u:object_r:vendor_configs_file:s0' "$TARGET"
getfattr -n security.selinux --only-values "$TARGET" > "$(dirname "$IMG")/mosey-manifest-selinux-label.txt"
cp "$TARGET" "$(dirname "$IMG")/manifest_mosey.xml"
python3 - "$TARGET" <<'PY'
import sys, xml.etree.ElementTree as ET
root=ET.parse(sys.argv[1]).getroot()
hal=root.find("./hal")
assert root.get("type")=="device"
assert hal is not None and hal.get("format")=="aidl"
assert hal.findtext("name")=="com.google.android.moseyservice"
assert hal.findtext("fqname")=="IMoseyService/default"
PY
{
  echo "status: VINTF_DECLARATION_ADDED"
  echo "manifest: /vendor/etc/vintf/manifest/manifest_mosey.xml"
  echo "hal: com.google.android.moseyservice / IMoseyService / default"
  echo "selinux_label: $(cat "$(dirname "$IMG")/mosey-manifest-selinux-label.txt")"
  echo "runtime_service_binary: NOT_INCLUDED"
  echo "runtime_binder_registration: NOT_TESTED"
  echo "this is a static VINTF declaration only; it is not a functional Mosey implementation"
} > "$REPORT"
umount "$MNT"
rmdir "$MNT"
trap - EXIT

e2fsck -fn "$OUT"
resize2fs -M "$OUT" || true
sha256sum "$OUT" > "$(dirname "$IMG")/vendor-mosey-vintf.sha256"
echo "Added exact Mosey VINTF declaration to $OUT"
echo "Runtime service binary is not included."

#!/system/bin/sh
# Read-only A31 storage and power baseline evidence.
# Run on the owner's already working A31; no mount, writes, or raw MMIO.
# Legacy evidence cannot establish the 6.6 bootloader handoff.
set -u

section() { printf '\n--- %s ---\n' "$1"; }

section identity
uname -r
if command -v getprop >/dev/null 2>&1; then
    printf 'device='; getprop ro.product.device
    printf 'model='; getprop ro.product.model
fi

section clock_framework
found=0
for p in /sys/kernel/debug/clk/clk_summary /d/clk/clk_summary; do
    if [ -r "$p" ]; then
        printf 'source=%s\n' "$p"
        head -n 3 "$p"
        grep -Ei '(^|[[:space:]])(clk26m|f_f26m_ck|ifr_pmic_[a-z0-9_]+|msdcpll|msdc[0-9_a-z]*|ulposc_sel|pwrap[a-z0-9_]*)[[:space:]]' "$p" | head -n 100
        found=1
        break
    fi
done
[ "$found" -eq 1 ] || printf 'unavailable: debugfs absent or unreadable; not mounted by this script\n'

section platform_binding
for d in /sys/bus/platform/devices/*; do
    [ -d "$d" ] || continue
    n="$(basename "$d")"
    case "$n" in
        *pwrap*|*1000d000*|*11230000*|*11240000*|*10001000*|*10000000*|*mt6358*|*s2mu106*)
            printf '%s driver=' "$n"
            if [ -L "$d/driver" ]; then basename "$(readlink "$d/driver")"; else printf 'unbound\n'; fi
            ;;
    esac
done

section mmc_hosts
for h in /sys/class/mmc_host/mmc*; do
    [ -d "$h" ] || continue
    printf '%s controller=' "$(basename "$h")"
    readlink -f "$h/device" 2>/dev/null || printf 'unavailable\n'
done
for p in /dev/block/platform/bootdevice /dev/block/by-name; do
    if [ -L "$p" ]; then printf '%s -> %s\n' "$p" "$(readlink "$p")"; fi
done

section relevant_regulators
for r in /sys/class/regulator/regulator.*; do
    [ -r "$r/name" ] || continue
    name="$(cat "$r/name" 2>/dev/null)"
    case "$name" in
        *vemc*|*VEMC*|*vmch*|*VMCH*|*vmc*|*VMC*)
            printf '%s' "$name"
            for prop in state status microvolts; do
                if [ -r "$r/$prop" ]; then
                    printf ' %s=%s' "$prop" "$(cat "$r/$prop" 2>/dev/null)"
                fi
            done
            printf '\n'
            ;;
    esac
done

section filesystems
grep -E '(^|[[:space:]])(ext4|erofs|f2fs)$' /proc/filesystems 2>/dev/null || :

section kernel_messages
# Restrict to driver-related lines; no full dmesg, device identifiers, or logs.
if dmesg >/dev/null 2>&1; then
    dmesg 2>/dev/null | grep -Ei 'pwrap|pmic.wrap|mt6358|msdc|mmc[0-9]:|infracfg|topckgen|deferred probe' | tail -n 100
else
    printf 'unavailable: dmesg permission denied\n'
fi

section limits
printf '%s\n' 'Read-only current-kernel evidence. Does not certify 6.6 runtime, clock ownership, or bootloader initialization.'

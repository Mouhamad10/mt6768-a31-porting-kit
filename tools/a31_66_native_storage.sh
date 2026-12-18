#!/usr/bin/env bash
# Same pinned providers as the native storage Image gate, in the cumulative build.
set -euo pipefail
kernel="$PWD/source-bundle/kernel-6.6"
if [[ $1 == verify ]]; then
clk_stage="$kernel/drivers/clk/mediatek/a31-native"
test -s "$kernel/Module.symvers"
llvm-readelf -h "$kernel/vmlinux" | tee reports/native-storage/vmlinux-elf.txt
grep -Eq 'Machine:.*AArch64' reports/native-storage/vmlinux-elf.txt
grep -E 'pwrap_(probe|mt6768|driver)' "$kernel/System.map" > reports/native-storage/pwrap-symbols.txt
strings "$kernel/vmlinux" > "$RUNNER_TEMP/a31-vmlinux-strings.txt"
grep -Fx 'mediatek,mt6768-pwrap' "$RUNNER_TEMP/a31-vmlinux-strings.txt" > reports/native-storage/pwrap-compatible.txt
grep -Fx 'mediatek,mt6768-pinctrl' "$RUNNER_TEMP/a31-vmlinux-strings.txt" > reports/native-storage/pinctrl-compatible.txt
for sym in mtk_eint_do_init mtk_eint_find_irq mtk_paris_pinctrl_probe; do
  grep -E "[[:space:]]$sym$" "$kernel/System.map" >> reports/native-storage/pinctrl-linked-symbols.txt
done
for sym in mtk_alloc_clk_data mtk_clk_register_gates mtk_clk_register_plls; do
  grep -E "[[:space:]]$sym$" "$kernel/System.map" >> reports/native-storage/clock-linked-symbols.txt
done
# Require real MT6768 clock compatible strings in the linked ELF.
python3 - "$clk_stage/clk-mt6768.c" "$RUNNER_TEMP/a31-vmlinux-strings.txt" <<'PY'
import re,sys,json
from pathlib import Path
src,strings=map(Path,sys.argv[1:])
matches=sorted(set(re.findall(r'"(mediatek,mt6768-[^"]+)"',src.read_text())))
assert matches
linked=set(strings.read_text().splitlines())
missing=sorted(set(matches)-linked)
Path("reports/native-storage/clock-linked-compatibles.json").write_text(json.dumps({"source_compatibles":matches,"missing":missing,"flashable":False},indent=2)+"\n")
assert not missing,missing
PY
grep -Fx 'mediatek,mt6768-mmc' "$RUNNER_TEMP/a31-vmlinux-strings.txt" > reports/native-storage/mmc-compatible.txt
for sym in mmc_dbg_register msdc_dump_info cqhci_irq gpio_dump_regs_range; do
  grep -E "[[:space:]]$sym$" "$kernel/System.map" >> reports/native-storage/mmc-linked-symbols.txt
done
exit 0
fi
[[ $1 == configure ]]
mkdir reports/native-storage
donor="$PWD/source-bundle/kernel-modules-6.6"
source="$donor/drivers/soc/mediatek/mtk-pmic-wrap.c"
test "$(sha256sum "$source" | cut -d' ' -f1)" = 0237268b9d355fce8ac61b17ddb4016a9ecb1dabad3dfb75e9489da91d5c0e81
grep -Fq '"mediatek,mt6768-pwrap"' "$source"
grep -Fq '"mediatek,mt6358"' "$source"
pin="$donor/drivers/pinctrl/mediatek"
parent="$kernel/drivers/pinctrl/mediatek"
stage="$parent/a31-native"
test ! -e "$stage"
mkdir "$stage"
# Keep a single MediaTek pinctrl implementation in this A31-only
# disposable kernel. The ordinary GKI build remains unchanged.
for src in pinctrl-mt6768 pinctrl-paris pinctrl-mtk-common-v2 mtk-eint; do
  test -s "$pin/$src.c"
  cp "$pin/$src.c" "$stage/"
done
cp "$pin/"*.h "$stage/"
# Use the real native GPIO diagnostic provider required by MMC.
test "$(sha256sum "$pin/pinctrl-mtk-common-v2_debug.c" | cut -d' ' -f1)" = a4bc59bafb58d18534f286a03ad003390dde731d072140286e65c44349e4f5a3
grep -Fq 'EXPORT_SYMBOL_GPL(gpio_dump_regs_range)' "$pin/pinctrl-mtk-common-v2_debug.c"
grep -Fq 'obj-y += pinctrl-paris.o pinctrl-mtk-common-v2_debug.o' "$pin/Makefile"
cp "$pin/pinctrl-mtk-common-v2_debug.c" "$stage/"
grep -Fq 'CONFIG_DEVICE_MODULES_EINT_MTK' "$stage/mtk-eint.h"
mapfile -t binding < <(grep -rlE '^#define[[:space:]]+MTK_PULL_SET_RSEL_MAX[[:space:]]' "$donor/include/dt-bindings" | sort)
test "${#binding[@]}" -eq 1
binding_header="${binding[0]}"
sha256sum "$binding_header" > reports/native-storage/rsel-binding.sha256
# Import a real Kconfig selection, not the object-probe -D alias.
python3 - "$parent" "$donor" <<'PY'
import sys,re
from pathlib import Path
p,d=map(Path,sys.argv[1:])
assert not re.search(r"(?m)^\s*(?:menu)?config\s+DEVICE_MODULES_EINT_MTK\b",(p/"Kconfig").read_text())
candidates=[x for x in (d/"drivers/pinctrl").rglob("Kconfig*") if x.is_file() and re.search(r"(?m)^\s*(?:menu)?config\s+DEVICE_MODULES_EINT_MTK\b",x.read_text(errors="replace"))]
assert candidates
Path("reports/native-storage/eint-donor-kconfig.txt").write_text("\n".join(x.read_text() for x in candidates))
k=p/"Kconfig"
k.write_text(k.read_text()+"\nconfig PINCTRL_A31_MT6768\n\tbool \"A31 MT6768 native pinctrl integration test\"\n\tdepends on ARCH_MEDIATEK && PINCTRL\n\tselect DEVICE_MODULES_EINT_MTK\n\nconfig DEVICE_MODULES_EINT_MTK\n\tbool\n")
m=p/"Makefile"
m.write_text("ifeq ($(CONFIG_PINCTRL_A31_MT6768),y)\nobj-y += a31-native/\nelse\n"+m.read_text()+"\nendif\n")
PY
printf '%s\n' 'obj-y := pinctrl-mt6768.o pinctrl-paris.o pinctrl-mtk-common-v2.o mtk-eint.o pinctrl-mtk-common-v2_debug.o' > "$stage/Makefile"
printf 'ccflags-y += -include %s -I%s -I%s -I%s -I%s\n' "$binding_header" "$pin" "$donor/include" "$parent" "$kernel/drivers/pinctrl" >> "$stage/Makefile"
sha256sum "$stage/"*.c "$stage/"*.h > reports/native-storage/pinctrl-source.sha256
# Select the coherent donor clock framework exclusively for this
# experimental A31 build. ACK and donor helper ABIs must not mix.
clock="$donor/drivers/clk/mediatek"
clk_parent="$kernel/drivers/clk/mediatek"
clk_stage="$clk_parent/a31-native"
mkdir "$clk_stage"
test "$(sha256sum "$clock/clk-mt6768.c" | cut -d' ' -f1)" = 39f9a9e0098983cd9d7264b823442b2c17a99c754b8bdb864bb2b1072b536eeb
test "$(sha256sum "$donor/include/dt-bindings/clock/mt6768-clk.h" | cut -d' ' -f1)" = eea69cc2653d2c4acfaff2cd05534c1f3d6d6a148917e8060729c1f56a668145
python3 tools/a31_66_clock_abi.py --donor "$clock" --kernel "$clk_parent" --out reports/native-storage/clock-abi.json --report-only
for src in clk-mt6768 clk-mtk clk-gate clk-mux clk-pll; do
  test -s "$clock/$src.c"
  cp "$clock/$src.c" "$clk_stage/"
done
cp "$clock/"*.h "$clk_stage/"
printf '%s\n' 'obj-y := clk-mt6768.o clk-mtk.o clk-gate.o clk-mux.o clk-pll.o' > "$clk_stage/Makefile"
python3 - "$clk_parent" <<'PY'
import sys
from pathlib import Path
p=Path(sys.argv[1])
k=p/"Kconfig"
k.write_text(k.read_text()+"\nconfig COMMON_CLK_A31_MT6768\n\tbool \"A31 native MT6768 clock framework integration test\"\n\tdepends on ARCH_MEDIATEK && COMMON_CLK_MEDIATEK\n")
m=p/"Makefile"
m.write_text("ifeq ($(CONFIG_COMMON_CLK_A31_MT6768),y)\nobj-y += a31-native/\nelse\n"+m.read_text()+"\nendif\n")
PY
sha256sum "$clk_stage/"*.c "$clk_stage/"*.h > reports/native-storage/clock-source.sha256
# Use the exact native MT6768 MMC driver, with its companion debug
# implementation. Do not register the generic ACK mtk-sd alongside it.
host="$donor/drivers/mmc/host"
mmc_parent="$kernel/drivers/mmc/host"
mmc_stage="$mmc_parent/a31-native"
mkdir "$mmc_stage"
grep -Fq '"mediatek,mt6768-mmc"' "$host/mtk-mmc.c"
grep -Eq 'CONFIG_DEVICE_MODULES_MMC_MTK_PRO.*mtk-mmc[.]o' "$host/Makefile"
cp "$host/mtk-mmc.c" "$host/mtk-mmc-dbg.c" "$host/"*.h "$mmc_stage/"
python3 - "$host" "$mmc_parent" "$mmc_stage" <<'PY'
import difflib,re,sys
from pathlib import Path
host,parent,stage=map(Path,sys.argv[1:])
k=parent/"Kconfig"
match=re.search(r"(?m)^config DEVICE_MODULES_MMC_DEBUG\s*\n[\s\S]*?(?=^config |\Z)",(host/"Kconfig").read_text())
assert match and "depends on MMC != n" in match.group()
assert not re.search(r"(?m)^config DEVICE_MODULES_MMC_DEBUG\b",k.read_text())
k.write_text(k.read_text()+"\n"+match.group()+"\nconfig MMC_A31_MT6768\n\tbool \"A31 MT6768 native MMC integration test\"\n\tdepends on MMC=y && ARCH_MEDIATEK\n\tselect DEVICE_MODULES_MMC_DEBUG\n\tselect MMC_CQHCI\n")
m=parent/"Makefile"
old=m.read_text()
pattern=r"(?m)^obj-\$\(CONFIG_MMC_MTK\)[ \t]*\+=[ \t]*mtk-sd[.]o[ \t]*$"
new,n=re.subn(pattern,lambda x:"ifeq ($(CONFIG_MMC_A31_MT6768),y)\nobj-y += a31-native/\nelse\n"+x.group()+"\nendif",old)
assert n==1,n
m.write_text(new)
p=stage/"mtk-mmc-dbg.c"
before=p.read_text()
after,n=re.subn(r'(?m)^(static\s+)(void\s+cqhci_prep_task_desc_dbg\s*\()',r'\1__maybe_unused \2',before)
assert n==1,n
p.write_text(after)
Path("reports/native-storage/mmc-debug-unused.patch").write_text("".join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),fromfile="donor/mtk-mmc-dbg.c",tofile="a31/mtk-mmc-dbg.c")))
PY
printf '%s\n' 'obj-y := mtk-mmc.o mtk-mmc-dbg.o' > "$mmc_stage/Makefile"
sha256sum "$mmc_stage/"*.c "$mmc_stage/"*.h > reports/native-storage/mmc-source.sha256
"$kernel/scripts/config" --file "$kernel/.config" -e PM_SLEEP -e PM_WAKELOCKS -e PINCTRL_A31_MT6768 -e COMMON_CLK_A31_MT6768 -e MMC_A31_MT6768
make -C "$kernel" ARCH=arm64 LLVM=1 olddefconfig
# PWRAP is an early storage dependency, not a late loadable module.
for symbol in MTK_PMIC_WRAP MFD_MT6397 REGULATOR_MT6358 MMC_MTK PINCTRL_A31_MT6768 DEVICE_MODULES_EINT_MTK COMMON_CLK_A31_MT6768 MMC_A31_MT6768 DEVICE_MODULES_MMC_DEBUG MMC_CQHCI; do
  grep -qx "CONFIG_${symbol}=y" "$kernel/.config"
done
mapfile -t aee < <(find "$donor" -type f -path '*/mt-plat/aee.h' | sort)
test "${#aee[@]}" -eq 1
aee_include="$(dirname "$(dirname "${aee[0]}")")"
sha256sum "${aee[0]}" > reports/native-storage/aee-header.sha256
mapfile -t rpmb < <(find "$donor" -type f -name rpmb-mtk.h | sort)
test "${#rpmb[@]}" -eq 1
rpmb_include="$(dirname "${rpmb[0]}")"
sha256sum "${rpmb[0]}" > reports/native-storage/rpmb-header.sha256
printf 'ccflags-y += -include %s -I%s -I%s -I%s -I%s -I%s\n' "$host/mtk-mmc-dbg.h" "$host" "$donor/include" "$aee_include" "$mmc_parent" "$rpmb_include" >> "$mmc_stage/Makefile"
git -C "$kernel" diff -- drivers/mmc/host > reports/native-storage/mmc-kbuild.patch
cp "$mmc_stage/Makefile" reports/native-storage/mmc-native.Makefile
printf 'ccflags-y += -I%s -I%s -I%s\n' "$clock" "$donor/include" "$aee_include" >> "$clk_stage/Makefile"
git -C "$kernel" diff -- drivers/clk/mediatek > reports/native-storage/clock-kbuild.patch
cp "$clk_stage/Makefile" reports/native-storage/clock-native.Makefile
target="$kernel/drivers/soc/mediatek/mtk-pmic-wrap.c"
test "$(sha256sum "$target" | cut -d' ' -f1)" = ca9acc633b81d35742530e1ba7437d646fba63f63032931cd144a57cbbc66c0e
grep -Eq 'CONFIG_MTK_PMIC_WRAP.*mtk-pmic-wrap[.]o' "$kernel/drivers/soc/mediatek/Makefile"
# Replace the single generic implementation in a disposable checkout;
# do not add a duplicate platform driver or change clock review gates.
cp "$source" "$target"
printf '\nCFLAGS_mtk-pmic-wrap.o += -I%s -I%s -I%s\n' "$donor/include" "$donor/drivers/soc/mediatek" "$aee_include" >> "$kernel/drivers/soc/mediatek/Makefile"
git -C "$kernel" diff --stat > reports/native-storage/source-diff-stat.txt
git -C "$kernel" diff -- drivers/soc/mediatek > reports/native-storage/pwrap-integration.patch
git -C "$kernel" diff -- drivers/pinctrl/mediatek > reports/native-storage/pinctrl-kbuild.patch
cp "$stage/Makefile" reports/native-storage/pinctrl-native.Makefile
cp "$kernel/.config" reports/native-storage/gki.config
make -C "$kernel" ARCH=arm64 LLVM=1 -j2 drivers/pinctrl/mediatek/a31-native/ 2>&1 | tee reports/native-storage/pinctrl-builtin.log
test -s "$stage/built-in.a"
llvm-ar t "$stage/built-in.a" | tee reports/native-storage/pinctrl-archive.txt
for obj in pinctrl-mt6768 pinctrl-paris pinctrl-mtk-common-v2 mtk-eint pinctrl-mtk-common-v2_debug; do
  grep -Eq "(^|/)$obj[.]o$" reports/native-storage/pinctrl-archive.txt
done
make -C "$kernel" ARCH=arm64 LLVM=1 -j2 drivers/clk/mediatek/a31-native/ 2>&1 | tee reports/native-storage/clock-builtin.log
test -s "$clk_stage/built-in.a"
llvm-ar t "$clk_stage/built-in.a" | tee reports/native-storage/clock-archive.txt
for obj in clk-mt6768 clk-mtk clk-gate clk-mux clk-pll; do
  grep -Eq "(^|/)$obj[.]o$" reports/native-storage/clock-archive.txt
done
make -C "$kernel" ARCH=arm64 LLVM=1 -j2 drivers/mmc/host/a31-native/ 2>&1 | tee reports/native-storage/mmc-builtin.log
llvm-ar t "$mmc_stage/built-in.a" | tee reports/native-storage/mmc-archive.txt
for obj in mtk-mmc mtk-mmc-dbg; do
  grep -Eq "(^|/)$obj[.]o$" reports/native-storage/mmc-archive.txt
  llvm-nm --undefined-only "$mmc_stage/$obj.o" > "reports/native-storage/$obj.undefined.txt"
done
llvm-nm --defined-only "$stage/pinctrl-mtk-common-v2_debug.o" > reports/native-storage/gpio-debug-defined.txt
grep -Eq '[[:space:]]T[[:space:]]gpio_dump_regs_range$' reports/native-storage/gpio-debug-defined.txt
llvm-nm --undefined-only "$stage/pinctrl-mtk-common-v2_debug.o" > reports/native-storage/gpio-debug-unresolved.txt

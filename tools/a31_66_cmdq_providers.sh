#!/usr/bin/env bash
set -euo pipefail
kernel="$PWD/source-bundle/kernel-6.6"
donor="$PWD/source-bundle/cmdq-provider-stage"
if [[ $1 == configure ]]; then
mkdir evidence
git -C source-bundle/kernel-modules-6.6 worktree add --detach "$donor" HEAD
# Import the actual native Kconfig declarations. The compile probe
# must use generated autoconf, not synthetic CONFIG -D switches.
python3 - "$kernel" "$donor" <<'PY'
import re,sys,json
from pathlib import Path
k,d=map(Path,sys.argv[1:])
wanted=("MTK_CMDQ_MBOX_EXT","MMPROFILE","MTK_MMPROFILE_SUPPORT","DEVICE_MODULES_MTK_SMI","DEVICE_MODULES_DRM_MEDIATEK","MTK_IRQ_DBG","DEVICE_MODULES_MTK_IOMMU","MTK_IOMMU_MISC","MTK_IOMMU_MISC_DBG")
candidates=list((d/"drivers/misc/mediatek/cmdq").rglob("Kconfig*"))+list((d/"drivers/misc/mediatek/mmp").rglob("Kconfig*"))+list((d/"drivers/misc/mediatek/smi").rglob("Kconfig*"))+list((d/"drivers/memory").rglob("Kconfig*"))
candidates+=list((d/"drivers/gpu/drm").rglob("Kconfig*"))+list((d/"drivers/misc/mediatek/sda").rglob("Kconfig*"))+list((d/"drivers/misc/mediatek/iommu").rglob("Kconfig*"))+list((d/"drivers/iommu").rglob("Kconfig*"))
existing=set()
for p in k.rglob("Kconfig*"):
    if p.is_file():
        existing.update(re.findall(r'(?m)^\s*(?:menu)?config\s+(\w+)',p.read_text(errors="replace")))
imported=[]
for sym in wanted:
    if sym in existing:
        imported.append({"symbol":sym,"source":"ACK existing"})
        continue
    matches=[]
    for p in candidates:
        if not p.is_file(): continue
        m=re.search(r'(?m)^(?:menu)?config[ \t]+'+sym+r'[ \t]*\n.*?(?=^(?:menuconfig|config|choice|endchoice|if|endif|menu|endmenu|source|comment)\b|\Z)',p.read_text(),re.S|re.M)
        if m: matches.append((p,m.group()))
    assert len(matches)==1,(sym,[str(p) for p,_ in matches])
    p,block=matches[0]
    imported.append({"symbol":sym,"source":str(p.relative_to(d)),"declaration":block})
# Preserve upstream declarations verbatim for this isolated probe.
fragment="\n".join(x["declaration"] for x in imported if "declaration" in x)
# The donor SMI prompt is visible only under COMPILE_TEST.
# Select it through a scoped tristate consumer rather than forcing
# a hidden symbol or globally enabling COMPILE_TEST.
fragment+="\nconfig A31_DSI_SMI_PROBE\n\ttristate \"A31 native DSI SMI compile probe\"\n\tdepends on ARCH_MEDIATEK\n\tselect DEVICE_MODULES_MTK_SMI\n"
fragment+="\nconfig A31_DRM_COMPOSITE_PROBE\n\ttristate \"A31 native DRM composite probe\"\n\tdepends on ARCH_MEDIATEK && DRM\n\tselect DEVICE_MODULES_DRM_MEDIATEK\n"
(k/"Kconfig.a31_dsi_probe").write_text(fragment+"\n")
root=k/"Kconfig"
root.write_text(root.read_text()+'\nsource "Kconfig.a31_dsi_probe"\n')
Path("evidence/native-kconfig.json").write_text(json.dumps(imported,indent=2)+"\n")
print(fragment)
PY
"$kernel/scripts/config" --file "$kernel/.config" -e ARCH_MEDIATEK -e DRM -e DRM_MIPI_DSI -e DRM_PANEL -e COMMON_CLK_MEDIATEK -e GENERIC_PHY -m MTK_CMDQ_MBOX_EXT -m MTK_IRQ_DBG -m DEVICE_MODULES_MTK_IOMMU -m MTK_IOMMU_MISC -m MTK_IOMMU_MISC_DBG -m MMPROFILE -e MTK_MMPROFILE_SUPPORT -m A31_DSI_SMI_PROBE -m A31_DRM_COMPOSITE_PROBE
exit 0
fi
[[ $1 == link ]]
native_smi="$donor/include/soc/mediatek/smi.h"
cp "$kernel/.config" evidence/gki.config
for sym in ARCH_MEDIATEK MTK_CMDQ_MBOX_EXT MTK_IRQ_DBG DEVICE_MODULES_MTK_IOMMU MTK_IOMMU_MISC MTK_IOMMU_MISC_DBG MMPROFILE A31_DSI_SMI_PROBE DEVICE_MODULES_MTK_SMI A31_DRM_COMPOSITE_PROBE DEVICE_MODULES_DRM_MEDIATEK; do
  grep -E "^CONFIG_${sym}=[ym]$" "$kernel/.config"
done
grep -E "^CONFIG_MTK_MMPROFILE_SUPPORT=[ym]$" "$kernel/.config"
python3 tools/a31_66_fix_smi_stub_linkage.py "$donor/include/soc/mediatek/smi.h"
mapfile -t aee < <(find "$donor" -type f -path '*/mt-plat/aee.h' | sort)
test "${#aee[@]}" -eq 1
aee_include="$(dirname "$(dirname "${aee[0]}")")"
# Compile actual native provider translation units in their own
# Kbuild directories; no dummy CMDQ, MMP or SMI implementations.
# Keep the successful DRM configuration and native source lock.
# Use the same native SMI and M4U headers proven in the successful
# 71-object DRM composite, scoped to CMDQ and SMI provider units.
native_m4u="$donor/include/dt-bindings/memory/mtk-memory-port.h"
test -s "$native_smi"
test -s "$native_m4u"
grep -Eq '^#define[[:space:]]+MTK_M4U_DOM_NR_MAX[[:space:]]+16\b' "$native_m4u"
# Find the pinned donor SIP header, not a fabricated command ID.
git -C "$donor" grep -n -w MTK_SIP_CMDQ_CONTROL -- '*.h' | tee evidence/cmdq-sip-header-search.txt
python3 - "$donor" "$kernel" <<'PY'
import hashlib,json,re,sys
from pathlib import Path
d,k=map(Path,sys.argv[1:])
matches=[]
for p in (d/"include").rglob("*.h"):
    raw=p.read_text(errors="replace")
    if re.search(r'(?m)^\s*#define\s+MTK_SIP_CMDQ_CONTROL\b',raw):
        matches.append(p)
assert len(matches)==1,[str(p) for p in matches]
sip=matches[0]
rel=sip.relative_to(d)
ack=k/rel
report={"native_path":str(rel),"native_sha256":hashlib.sha256(sip.read_bytes()).hexdigest(),"ack_same_path_exists":ack.is_file(),"ack_sha256":hashlib.sha256(ack.read_bytes()).hexdigest() if ack.is_file() else None,"scope":"compile only; firmware compatibility not verified"}
Path("evidence/cmdq-sip-header.json").write_text(json.dumps(report,indent=2)+"\n")
Path("evidence/cmdq-sip-path.txt").write_text(str(sip)+"\n")
print(json.dumps(report,indent=2))
PY
native_sip="$(cat evidence/cmdq-sip-path.txt)"
for obj in mtk-cmdq-helper-ext mtk-cmdq-mailbox-ext cmdq-util; do
  printf '\nCFLAGS_%s.o += -include %s -include %s -include %s\n' "$obj" "$native_m4u" "$native_smi" "$native_sip" >> "$donor/drivers/misc/mediatek/cmdq/mailbox/Makefile"
done
printf '\nCFLAGS_mtk-smi-dbg.o += -include %s -include %s\n' "$native_m4u" "$native_smi" >> "$donor/drivers/misc/mediatek/smi/Makefile"
printf '\nCFLAGS_mtk-smi.o += -include %s -include %s\n' "$native_m4u" "$native_smi" >> "$donor/drivers/memory/Makefile"
git -C "$donor" diff -- drivers/misc/mediatek/cmdq/mailbox/Makefile drivers/misc/mediatek/smi/Makefile drivers/memory/Makefile > evidence/provider-kbuild.patch
failures=0
for rel in \
  drivers/misc/mediatek/cmdq/mailbox/mtk-cmdq-helper-ext.c \
  drivers/misc/mediatek/cmdq/mailbox/mtk-cmdq-mailbox-ext.c \
  drivers/misc/mediatek/cmdq/mailbox/cmdq-util.c \
  drivers/misc/mediatek/mmp/src/mmprofile.c \
  drivers/misc/mediatek/smi/mtk-smi-dbg.c \
  drivers/memory/mtk-smi.c; do
  src="$donor/$rel"
  dir="$(dirname "$src")"
  obj="$(basename "$src" .c)"
  test -s "$src"
  test -s "$dir/Makefile"
  cp "$dir/Makefile" "evidence/$obj.Makefile"
  sha256sum "$src" | tee -a evidence/provider-source-sha256.txt
  if make -C "$kernel" ARCH=arm64 LLVM=1 M="$dir" DEVICE_MODULES_PATH="$donor" KCFLAGS="-I$donor/include -I$aee_include" -j2 "$obj.o" 2>&1 | tee "evidence/$obj.compile.log"; then
    test -s "$dir/$obj.o"
    llvm-readelf -h "$dir/$obj.o" > "evidence/$obj.elf.txt"
    grep -Eq 'Machine:.*AArch64' "evidence/$obj.elf.txt"
    cp "$dir/$obj.o" evidence/
  else
    failures=$((failures+1))
  fi
done
cmdq="$donor/drivers/misc/mediatek/cmdq/mailbox"
grep -Fx 'CONFIG_MTK_CMDQ_MBOX_EXT=m' "$kernel/.config"
make -C "$kernel" ARCH=arm64 LLVM=1 M="$cmdq" DEVICE_MODULES_PATH="$donor" \
  KCFLAGS="-I$donor/include -I$aee_include" -j2 mtk-cmdq-drv-ext.o \
  2>&1 | tee evidence/cmdq-native.log
cp "$cmdq/mtk-cmdq-drv-ext.o" evidence/mtk-cmdq-drv-ext.o.kbuild
python3 - <<'PY'
import json, subprocess
from pathlib import Path
out=Path("evidence")
target=out/"mtk-cmdq-drv-ext.o.kbuild"
assert target.read_bytes()[:6]==b"\x7fELF\x02\x01" and target.read_bytes()[16:20]==b"\x01\x00\xb7\x00"
def symbols(path,flag):
    raw=subprocess.check_output(["llvm-nm","--extern-only",flag,str(path)],text=True)
    return {line.split()[-1] for line in raw.splitlines() if line.strip()}
members=[out/(n+".o") for n in ("mtk-cmdq-mailbox-ext","mtk-cmdq-helper-ext","cmdq-util")]
defs=set.union(*(symbols(p,"--defined-only") for p in members))
imports=set.union(*(symbols(p,"--undefined-only") for p in members))-defs
assert {"cmdq_thrd_irq_history_record","cmdq_mbox_reset_hw_id","cmdq_mbox_set_hw_id","init_module"}<=defs
assert defs==symbols(target,"--defined-only"),defs^symbols(target,"--defined-only")
assert imports==symbols(target,"--undefined-only"),imports^symbols(target,"--undefined-only")
(out/"cmdq-native.json").write_text(json.dumps(dict(definitions=sorted(defs),imports=sorted(imports),modpost_verified=False,flashable=False),indent=2)+"\n")
PY
irq_dir="$donor/drivers/misc/mediatek/sda"
iommu_dir="$donor/drivers/misc/mediatek/iommu"
printf '\nCFLAGS_irq-dbg.o += -DCONFIG_MTK_IRQ_DBG_MODULE=1 -include %s\n' "$native_sip" >> "$irq_dir/Makefile"
python3 - "$iommu_dir/iommu_debug.c" "$native_m4u" "$native_smi" <<'PY'
import re,sys
from pathlib import Path
p=Path(sys.argv[1]); raw=p.read_text()
matches=list(re.finditer(r'(?m)^#define pr_fmt\(fmt\)[^\n]*$',raw))
assert len(matches)==1
i=matches[0].end()
p.write_text(raw[:i]+"\n"+''.join('#include "'+h+'"\n' for h in sys.argv[2:])+raw[i:])
PY
make -C "$kernel" ARCH=arm64 LLVM=1 M="$irq_dir" DEVICE_MODULES_PATH="$donor" \
  KCFLAGS="-I$donor/include -I$aee_include" -j2 irq-dbg.o 2>&1 | tee evidence/irq-dbg.native.log
make -C "$kernel" ARCH=arm64 LLVM=1 M="$iommu_dir" DEVICE_MODULES_PATH="$donor" \
  KCFLAGS="-I$donor/include -I$aee_include" -j2 iommu_debug.o 2>&1 | tee evidence/iommu_debug.native.log
cp "$irq_dir/irq-dbg.o" "$iommu_dir/iommu_debug.o" evidence/
printf '%s\n' \
  "$iommu_dir/iommu_debug.o" "$irq_dir/irq-dbg.o" \
  "$donor/drivers/misc/mediatek/mmp/src/mmprofile.o" \
  "$donor/drivers/memory/mtk-smi.o" \
  "$donor/drivers/misc/mediatek/smi/mtk-smi-dbg.o" \
  "$cmdq/mtk-cmdq-drv-ext.o" > evidence/modules.order
# Single-object builds do not request Kbuild's module member lists.
while IFS= read -r obj; do
  test -s "$obj"
  dir="$(dirname "$obj")"
  mod="${obj%.o}.mod"
  make -C "$kernel" -f scripts/Makefile.build srctree=. objtree=. AWK=awk CONFIG_SHELL=/bin/bash \
    ARCH=arm64 SRCARCH=arm64 KBUILD_EXTMOD="$dir" obj="$dir" \
    DEVICE_MODULES_PATH="$donor" KBUILD_MODULES=1 need-modorder=1 "$mod"
  test -s "$mod"
  cp "$mod" evidence/
done < evidence/modules.order
test "$(wc -l < "$cmdq/mtk-cmdq-drv-ext.mod")" -eq 3
test "$failures" -eq 0
grep -qx CONFIG_MODVERSIONS=y evidence/gki.config
cmp evidence/gki.config "$kernel/.config"
test -s "$kernel/arch/arm64/boot/Image"
sha256sum "$kernel/arch/arm64/boot/Image" > evidence/Image.sha256
cp "$kernel/Module.symvers" evidence/kernel.symvers
cp "$kernel/include/config/kernel.release" evidence/kernel.release
"$kernel/scripts/mod/modpost" -M -e -m -i evidence/kernel.symvers \
  -o evidence/matched.symvers -T evidence/modules.order 2>&1 | tee evidence/matched.log
for symbol in smi_lock mt_irq_dump_status mmprofile_log_ex mtk_iommu_register_fault_callback mtk_smi_dbg_hang_detect; do
  awk -v sym="$symbol" '$2 == sym { n++ } END { exit n != 1 }' evidence/matched.symvers
done
while IFS= read -r obj; do
  name="$(basename "${obj%.o}")"
  awk -v self="${obj%.o}" '$3 != self' evidence/matched.symvers > "$PWD/peers.symvers"
  make -C "$kernel" ARCH=arm64 LLVM=1 M="$(dirname "$obj")" DEVICE_MODULES_PATH="$donor" \
    KCFLAGS="-I$donor/include -I$aee_include" KBUILD_EXTRA_SYMBOLS="$PWD/peers.symvers" \
    -j2 "$name.ko" 2>&1 | tee "evidence/$name.link.log"
  cp "${obj%.o}.ko" evidence/
  modprobe --show-modversions "evidence/$name.ko" > "evidence/$name.versions"
  modinfo -F vermagic "evidence/$name.ko" > "evidence/$name.vermagic"
  modinfo -F depends "evidence/$name.ko" > "evidence/$name.depends"
done < evidence/modules.order
python3 - <<'PY'
import json
from pathlib import Path
root=Path("evidence")
release=(root/"kernel.release").read_text().strip()
symbols={}
for table in ("kernel.symvers","matched.symvers"):
    for line in (root/table).read_text().splitlines():
        crc,sym,owner,*_=line.split()
        assert sym not in symbols,sym
        symbols[sym]=(int(crc,16),Path(owner).name.replace("-","_"))
mods=(root/"modules.order").read_text().splitlines()
assert len(set(mods))==len(mods)==6
report={}
for obj in mods:
    name=Path(obj).stem
    assert (root/(name+".ko")).stat().st_size>0
    assert (root/(name+".vermagic")).read_text().split()[0]==release
    deps=set()
    seen=set()
    for row in (root/(name+".versions")).read_text().splitlines():
        crc,sym=row.split()
        expected,owner=symbols[sym]
        assert int(crc,16)==expected,(name,sym,crc,expected)
        seen.add(sym)
        if owner!="vmlinux":
            deps.add(owner)
    assert "module_layout" in seen,name
    actual=set(filter(None,(root/(name+".depends")).read_text().strip().replace("-","_").split(",")))
    assert deps==actual,(name,deps,actual)
    report[name]=dict(import_crcs=len(seen),depends=sorted(deps))
expected={"iommu_debug":[],"irq-dbg":[],"mmprofile":[],"mtk-smi":[],
          "mtk-smi-dbg":["mtk_smi"],
          "mtk-cmdq-drv-ext":["iommu_debug","irq_dbg","mmprofile","mtk_smi_dbg"]}
assert {k:v["depends"] for k,v in report.items()}==expected,report
(root/"matched-link.json").write_text(json.dumps(dict(release=release,modules=report,flashable=False),indent=2)+"\n")
PY
(cd evidence && sha256sum * > SHA256SUMS)

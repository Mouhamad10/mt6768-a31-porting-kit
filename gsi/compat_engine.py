#!/usr/bin/env python3
"""Conditional A31 System-image compatibility engine. Safe/idempotent edits only; binary patching is diagnostic."""
import os, re, json, pathlib
ROOT=pathlib.Path(os.environ.get("SYSROOT","sysroot"))
DENSITY=os.environ.get("LCD_DENSITY","420")
REPORT=pathlib.Path("compat-report.json")
report={"device":"Samsung A31 MT6768 / vendor Android 12 / kernel 4.14","stages":[],"changed":[],"warnings":[]}
def record(stage,status,details): report["stages"].append({"stage":stage,"status":status,"details":details})
def stage1():
 changes=[]
 for p in ROOT.rglob("build.prop"):
  try:s=p.read_text(errors="replace")
  except Exception:continue
  ns=re.sub(r"(?m)^ro.sf.lcd_density=.*$",f"ro.sf.lcd_density={DENSITY}",s) if "ro.sf.lcd_density=" in s else s.rstrip()+f"\nro.sf.lcd_density={DENSITY}\n"
  if ns!=s:p.write_text(ns);changes.append(str(p))
 record("1-base-properties","applied" if changes else "no-change",{"density":DENSITY,"files":changes});report["changed"]+=changes
def stage2():
 ev=[]
 for p in ROOT.rglob("*"):
  if p.is_file() and any(k in str(p).lower() for k in ("netbpfload","netd.o","netd@funcs.o","libservice-connectivity.so","libnetd_updatable.so")):ev.append(str(p))
 record("2-bpf-network","needs-review" if ev else "not-applicable",{"evidence_files":ev})
 report["warnings"].append("BPF/kernel-4.14 compatibility is audited, not binary-patched: object/verifier and ELF offsets require ROM-specific validation.")
def stage3():
 found=[str(p) for p in ROOT.rglob("*") if p.is_file() and (p.name.endswith(".capex") or "_compressed.apex" in p.name)]
 record("3-apex","needs-review" if found else "not-applicable",{"compressed_apex":found})
 if found:report["warnings"].append("Compressed APEX detected; matching-version payload extraction/replacement is review-gated.")
def stage4():
 pats=("oplus","oppo","qualcomm","qti","soundtrigger","geocoder","performance","composer")
 found=[str(p) for p in ROOT.rglob("*") if p.is_file() and any(k in p.name.lower() for k in pats)]
 record("4-framework-hal","needs-review" if found else "not-applicable",{"candidate_paths":found[:250],"candidate_count":len(found)})
 report["warnings"].append("DEX/ELF Framework/HAL mutations require signature/version-aware validation; vendor and boot fixes are outside system.img.")
def stage5():
 hits=[]
 for p in ROOT.rglob("platform.xml"):
  try:s=p.read_text(errors="replace")
  except:continue
  hits+= [{"file":str(p),"gid":m.group(1)} for m in re.finditer(r'<group\s+gid="([^"]+)"',s)]
 size=sum(x.stat().st_size for x in ROOT.rglob("*") if x.is_file())
 record("5-validation","audit",{"platform_xml_groups":hits,"tree_bytes":size})
def main():
 for f in (stage1,stage2,stage3,stage4,stage5):f()
 REPORT.write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=="__main__":main()

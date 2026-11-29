#!/usr/bin/env python3
"""Evidence-gated A31 system compatibility audit and safe property recipe."""
import os,re,json,pathlib
ROOT=pathlib.Path(os.environ.get("SYSROOT","sysroot")); DENSITY=os.environ.get("LCD_DENSITY","420")
REPORT=pathlib.Path("compat-report.json")
report={"device":"Samsung A31 MT6768 / stock vendor Android 12 / kernel 4.14","stages":[],"changed":[],"warnings":[]}
def record(stage,status,details):report["stages"].append({"stage":stage,"status":status,"details":details})
def stage1():
 changes=[]
 for p in ROOT.rglob("build.prop"):
  try:s=p.read_text(errors="replace")
  except OSError:continue
  if "ro.sf.lcd_density=" in s:ns=re.sub(r"(?m)^ro.sf.lcd_density=.*$",f"ro.sf.lcd_density={DENSITY}",s)
  else:ns=s.rstrip()+f"\nro.sf.lcd_density={DENSITY}\n"
  if ns!=s:p.write_text(ns);changes.append(str(p))
 record("1-base-properties","applied" if changes else "no-change",{"density":DENSITY,"files":changes});report["changed"]+=changes
def stage2():
 keys=("netbpfload","netd.o","netd@funcs.o","libservice-connectivity.so","libnetd_updatable.so","bpf")
 ev=[]
 for p in ROOT.rglob("*"):
  if p.is_file() and any(k in p.name.lower() for k in keys):ev.append(str(p))
 record("2-bpf-network","needs-review" if ev else "not-applicable",{"candidates":ev})
 if ev:report["warnings"].append("BPF files found. Kernel 4.14 incompatibility requires object/verifier/ELF evidence; no offsets or binaries are blindly patched.")
def stage3():
 found=[str(p) for p in ROOT.rglob("*") if p.is_file() and (p.name.endswith(".capex") or "_compressed.apex" in p.name)]
 record("3-apex","needs-review" if found else "not-applicable",{"compressed_apex":found})
 if found:report["warnings"].append("Compressed APEX found. No replacement is applied until payload/version/signature compatibility is established.")
def stage4():
 keys=("oplus","oppo","qualcomm","qti","soundtrigger","geocoder","performance","composer","bluetooth")
 found=[str(p) for p in ROOT.rglob("*") if p.is_file() and any(k in p.name.lower() for k in keys)]
 record("4-framework-hal","needs-review" if found else "not-applicable",{"candidate_paths":found[:300],"candidate_count":len(found)})
 if found:report["warnings"].append("Framework/HAL candidates inventoried only. System-only image cannot patch vendor/boot; DEX/ELF mutation is gated on validated signatures/versions.")
def stage5():
 groups=[]
 for p in ROOT.rglob("platform.xml"):
  try:s=p.read_text(errors="replace")
  except OSError:continue
  groups.extend({"file":str(p),"gid":m.group(1)} for m in re.finditer(r'<group\s+gid="([^"]+)"',s))
 total=sum(p.stat().st_size for p in ROOT.rglob("*") if p.is_file())
 record("5-validation","audit",{"platform_xml_groups":groups,"tree_bytes":total,"changed_files":report["changed"]})
def main():
 for fn in (stage1,stage2,stage3,stage4,stage5):fn()
 REPORT.write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=="__main__":main()

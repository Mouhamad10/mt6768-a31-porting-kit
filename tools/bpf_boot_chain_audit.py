#!/usr/bin/env python3
"""Read-only audit of the Android init BPF -> netd boot chain in an extracted System tree."""
from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path

ROOTS = ("system/etc/init", "system/system_ext/etc/init", "system/product/etc/init")

def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def audit(root: Path, apex_root: Path | None = None) -> dict:
    root=root.resolve(strict=True)
    apex_root=apex_root.resolve() if apex_root else None
    rc_files=[]
    system_rc_files=[]
    for rel in ROOTS:
        base=root/rel
        if base.is_dir():
            system_rc_files.extend(p for p in base.rglob("*.rc") if p.is_file() and not p.is_symlink())
    apex_rc_files=[]
    if apex_root and apex_root.is_dir():
        apex_rc_files.extend(p for p in apex_root.rglob("*.rc") if p.is_file() and not p.is_symlink())
    rc_files=system_rc_files+apex_rc_files
    services=[]; actions=[]; imports=[]
    service_re=re.compile(r"^\s*service\s+(\S+)\s+(\S+)")
    action_re=re.compile(r"^\s*on\s+(.+)")
    import_re=re.compile(r"^\s*import\s+(\S+)")
    for path in sorted(set(rc_files)):
        try: lines=path.read_text(errors="replace").splitlines()
        except OSError: continue
        if path.is_relative_to(root):
            rel=path.relative_to(root).as_posix()
        else:
            rel="apex-extracted/"+path.relative_to(apex_root).as_posix()
        i=0
        while i<len(lines):
            line=lines[i]
            m=service_re.match(line)
            if m:
                name,command=m.groups(); start=i+1; opts=[]; j=i+1
                while j<len(lines):
                    x=lines[j]
                    if x.strip() and not x.lstrip().startswith("#") and not x[0].isspace(): break
                    stripped=x.strip()
                    if stripped and not stripped.startswith("#"): opts.append(stripped)
                    j+=1
                binary=None
                candidate=None
                if command.startswith("/system/"):
                    candidate=root/command.lstrip("/")
                elif command.startswith("/apex/") and apex_root:
                    parts=Path(command).parts
                    if len(parts)>=4:
                        candidate=apex_root/parts[2]/"root"/Path(*parts[3:])
                binary=None
                if candidate is not None:
                    binary={"path":command,"extracted_path":str(candidate),"exists":candidate.exists(),"is_symlink":candidate.is_symlink(),
                            "sha256":sha256(candidate) if candidate.is_file() and not candidate.is_symlink() else None}
                services.append({"name":name,"command":command,"file":rel,"line":start,
                                 "options":opts,"binary":binary,
                                 "disabled_stub":command in ("/system/bin/false","/system/bin/true")})
                i=j; continue
            m=action_re.match(line)
            if m:
                trigger=m.group(1); cmds=[]; j=i+1
                while j<len(lines):
                    x=lines[j]
                    if x.strip() and not x.lstrip().startswith("#") and not x[0].isspace(): break
                    stripped=x.strip()
                    if stripped and not stripped.startswith("#") and re.search(r"bpf|netd",stripped,re.I):
                        cmds.append({"line":j+1,"command":stripped})
                    j+=1
                if re.search(r"bpf|netd",trigger,re.I) or cmds:
                    actions.append({"file":rel,"line":start if (start:=i+1) else i+1,"trigger":trigger,"commands":cmds})
                i=j; continue
            m=import_re.match(line)
            if m and re.search(r"bpf|netd",m.group(1),re.I):
                imports.append({"file":rel,"line":i+1,"target":m.group(1)})
            i+=1
    bpf_services=[s for s in services if s["name"] in ("bpfloader","netbpfload","mdnsd_netbpfload","mdnsd_loadbpf","mdnsd_netbpfload")]
    netd_services=[s for s in services if s["name"]=="netd"]
    all_text=[]
    for p in sorted(set(rc_files)):
        try:
            rel=p.relative_to(root).as_posix() if p.is_relative_to(root) else "apex-extracted/"+p.relative_to(apex_root).as_posix()
            all_text.append((rel,p.read_text(errors="replace")))
        except OSError: pass
    prop_waits=[]; prop_sets=[]
    for rel,content in all_text:
        for no,line in enumerate(content.splitlines(),1):
            if re.search(r"wait_for_prop\s+bpf\.progs_loaded\s+1",line):
                prop_waits.append({"file":rel,"line":no,"text":line.strip()})
            if re.search(r"setprop\s+bpf\.progs_loaded\s+1",line):
                prop_sets.append({"file":rel,"line":no,"text":line.strip()})
    disabled=[s for s in bpf_services if s["disabled_stub"] or "disabled" in s["options"]]
    return {
        "schema":"a31-bpf-init-chain-audit-v1",
        "system_root":str(root),
        "init_rc_count":len(set(system_rc_files)),
        "apex_init_rc_count":len(set(apex_rc_files)),
        "apex_root":str(apex_root) if apex_root else None,
        "bpf_services":bpf_services,
        "netd_services":netd_services,
        "bpf_or_netd_actions":actions,
        "bpf_or_netd_imports":imports,
        "bpf_property_waits":prop_waits,
        "bpf_property_sets":prop_sets,
        "loader_disabled_or_stubbed":bool(disabled),
        "interpretation":{
            "loader_state":"DISABLED_OR_STUBBED" if disabled else ("SERVICE_DECLARED" if bpf_services else "NO_SYSTEM_INIT_SERVICE_FOUND"),
            "property_wait_without_setter":bool(prop_waits and not prop_sets),
            "runtime_bpf_load_proven":False,
            "note":"Static init inspection only. It does not prove service execution, kernel verifier support, or that netd can initialize its pinned BPF maps."
        }
    }

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("system_root",type=Path)
    ap.add_argument("--apex-root",type=Path,help="Extracted APEX payload root containing <apex-name>/root/")
    ap.add_argument("--output",type=Path,default=Path("bpf-boot-chain-audit.json"))
    a=ap.parse_args()
    report=audit(a.system_root,a.apex_root)
    a.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"loader_state":report["interpretation"]["loader_state"],
                      "bpf_services":len(report["bpf_services"]),
                      "netd_services":len(report["netd_services"]),
                      "property_waits":len(report["bpf_property_waits"]),
                      "property_sets":len(report["bpf_property_sets"])},indent=2))
    return 0

if __name__=="__main__": raise SystemExit(main())

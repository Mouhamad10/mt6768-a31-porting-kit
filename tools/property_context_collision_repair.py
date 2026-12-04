#!/usr/bin/env python3
"""Narrow, evidence-gated repair for the A31 wvkprov property-context collision.

Only removes the duplicated system_ext prefix when the matching vendor prefix
and vendor SELinux type are present exactly as observed in the One UI 9.5/A31
forensic evidence. The vendor rule is preserved. All other collisions are left
untouched and reported as blockers.
"""
from __future__ import annotations
import argparse, hashlib, json, re, sys, tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.insert(0,str(HERE.parent/"gsi"))
import patch_transaction as tx
import property_contexts_audit as pca

KEY="init.svc.vendor.wvkprov_server_hal"
SYSTEM_REL="system/system_ext/etc/selinux/system_ext_property_contexts"
VENDOR_REL="etc/selinux/vendor_property_contexts"
SYSTEM_CONTEXT="u:object_r:wvkprov_prop:s0"
VENDOR_CONTEXT="u:object_r:vendor_wvkprov_prop:s0"


def file_sha(path:Path)->str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()


def type_declarations(root:Path, name:str):
    found=[]
    pattern=re.compile(r"\(type\s+"+re.escape(name)+r"(?:\s|\))")
    for p in root.rglob("*.cil"):
        if p.is_symlink() or not p.is_file(): continue
        try:
            for no,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                if pattern.search(line):
                    found.append({"file":p.relative_to(root).as_posix(),"line":no,"text":line.strip()[:300]})
        except OSError: pass
    return found


def parse_single_line(root:Path, row:dict):
    path=root/row["file"]
    lines=path.read_text(errors="strict").splitlines(keepends=True)
    if row["line"]<1 or row["line"]>len(lines):
        raise ValueError("property-context line number is outside the file")
    raw=lines[row["line"]-1]
    stripped=re.split(r"\s+#",raw.strip(),maxsplit=1)[0].strip()
    cols=stripped.split()
    if len(cols)<2: raise ValueError("property-context row has invalid grammar")
    key,context=cols[:2]
    tail=cols[2:]
    mode="exact" if "exact" in tail else "prefix"
    return path,raw,{"key":key,"context":context,"mode":mode,"extra":[x for x in tail if x not in ("exact","prefix")]}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--system-root",required=True,type=Path)
    ap.add_argument("--vendor-root",required=True,type=Path)
    ap.add_argument("--report",required=True,type=Path)
    ap.add_argument("--transaction-report",type=Path)
    ap.add_argument("--backup-dir",type=Path)
    ap.add_argument("--apply",action="store_true")
    a=ap.parse_args()
    system=a.system_root.resolve(strict=True); vendor=a.vendor_root.resolve(strict=True)
    report_path=a.report.resolve()
    txn_report=(a.transaction_report or report_path.with_name(report_path.stem+".transaction.json")).resolve()
    backup_dir=(a.backup_dir or report_path.with_name(report_path.stem+".backups")).resolve()
    result={"schema":"a31-property-context-repair-v1","targeted_key":KEY,
            "mode":"apply" if a.apply else "dry_run","system_root":str(system),"vendor_root":str(vendor),
            "status":"BLOCKED","changes":[],"rollback":"not_needed"}

    before=pca.audit(system,compare_roots=[vendor])
    rows=before["duplicate_prefix_keys"].get(KEY,[])
    result["pre_audit"]={"duplicate_prefix_count":len(rows),
                         "conflicting":KEY in before["conflicting_prefix_contexts"],
                         "parse_errors":len(before["parse_errors"])}
    if not rows:
        result["status"]="NO_CONFLICT"
        result["reason"]="The targeted duplicate prefix is absent; no file was changed."
        result["post_audit"]=result["pre_audit"]
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps({"status":result["status"],"changes":0,"report":str(report_path)},indent=2))
        return 0
    if before["parse_errors"]:
        result["reason"]="Property-context parser reported errors; collision repair is blocked until the complete rule set parses."
        result["parse_errors"]=before["parse_errors"][:100]
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        return 2
    if len(rows)!=2:
        result["reason"]=f"Expected exactly two definitions for {KEY}; found {len(rows)}. No mutation."
        result["definitions"]=rows
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps({"status":result["status"],"definitions":len(rows),"report":str(report_path)},indent=2))
        return 2

    sys_rows=[x for x in rows if x["source"]=="primary" and x["file"]==SYSTEM_REL]
    vendor_rows=[x for x in rows if x["source"]=="compare_1" and x["file"]==VENDOR_REL]
    if len(sys_rows)!=1 or len(vendor_rows)!=1:
        result["reason"]="Collision provenance differs from the validated system_ext/vendor file pair; no mutation."
        result["definitions"]=rows
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps({"status":result["status"],"report":str(report_path)},indent=2))
        return 2

    try:
        sys_path,old_line,sys_parsed=parse_single_line(system,sys_rows[0])
        vendor_path,vendor_line,vendor_parsed=parse_single_line(vendor,vendor_rows[0])
    except (OSError,UnicodeError,ValueError) as exc:
        result["reason"]=f"Could not validate the exact conflicting lines: {exc}"
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        return 2

    result["system_definition"]={"file":SYSTEM_REL,"line":sys_rows[0]["line"],**sys_parsed,
                                 "sha256_before":file_sha(sys_path)}
    result["vendor_definition"]={"file":VENDOR_REL,"line":vendor_rows[0]["line"],**vendor_parsed,
                                 "sha256":file_sha(vendor_path)}
    if (sys_parsed!={"key":KEY,"context":SYSTEM_CONTEXT,"mode":"prefix","extra":[]} or
        vendor_parsed!={"key":KEY,"context":VENDOR_CONTEXT,"mode":"prefix","extra":[]}):
        result["reason"]="The exact key/context/mode pair differs from the validated repair signature; no mutation."
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        return 2

    vendor_types=type_declarations(vendor,"vendor_wvkprov_prop")
    system_types=type_declarations(system,"wvkprov_prop")
    vendor_cil_mentions=[]
    vendor_read_allow=[]
    for p in vendor.rglob("*.cil"):
        if p.is_symlink() or not p.is_file(): continue
        try:
            for no,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                if "vendor_wvkprov_prop" in line:
                    vendor_cil_mentions.append({"file":p.relative_to(vendor).as_posix(),"line":no,"text":line.strip()[:1000]})
                    if re.search(r"\(allow\s+bsd_31_0\s+vendor_wvkprov_prop\s+\(file\s+\(read\b",line):
                        vendor_read_allow.append({"file":p.relative_to(vendor).as_posix(),"line":no,"text":line.strip()[:500]})
        except OSError: pass
    result["policy_type_evidence"]={"vendor_wvkprov_prop":vendor_types,"system_wvkprov_prop":system_types,
                                    "vendor_cil_mentions":vendor_cil_mentions[:100],
                                    "vendor_bsd_read_allow":vendor_read_allow}
    if not vendor_types:
        result["reason"]="vendor_wvkprov_prop is not declared in vendor CIL; no mutation."
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        return 2
    if not vendor_read_allow:
        result["reason"]="vendor_wvkprov_prop has no bsd_31_0 read allow rule; no mutation."
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        return 2

    vendor_service_rc=[]
    vendor_service_files=[]
    service_binaries=[]
    for p in vendor.rglob("*"):
        if p.is_symlink() or not p.is_file(): continue
        if "wvkprov" in p.name.lower():
            vendor_service_files.append(p.relative_to(vendor).as_posix())
        if p.suffix==".rc":
            try:
                for no,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                    match=re.match(r"\s*service\s+vendor\.wvkprov_server_hal\s+(\S+)",line)
                    if match:
                        command=match.group(1)
                        if command.startswith("/vendor/"):
                            rel=command[len("/vendor/"):]
                            binary=vendor/rel
                            try:
                                resolved=binary.resolve(strict=True)
                                if resolved.is_relative_to(vendor) and resolved.is_file():
                                    service_binaries.append({"file":rel,"resolved_file":resolved.relative_to(vendor).as_posix(),
                                                            "sha256":file_sha(resolved),"size":resolved.stat().st_size})
                            except OSError: pass
                        vendor_service_rc.append({"file":p.relative_to(vendor).as_posix(),"line":no,
                                                  "text":line.strip()[:300],"command":command})
            except OSError: pass
    result["vendor_service_evidence"]={"matching_files":vendor_service_files[:100],
                                       "init_rc_lines":vendor_service_rc[:100],
                                       "service_binaries":service_binaries}
    if not vendor_service_rc:
        result["reason"]="The matching vendor.wvkprov_server_hal init service declaration was not found; no mutation."
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        return 2
    result["vendor_service_evidence"]["service_binary_missing"] = not bool(service_binaries)

    if not a.apply:
        result["status"]="ELIGIBLE_DRY_RUN"
        result["reason"]="Exact cross-tree duplicate verified; vendor context and vendor CIL type are present. Dry-run only."
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps({"status":result["status"],"target":SYSTEM_REL,"report":str(report_path)},indent=2))
        return 0

    plan={"schema_version":1,"operations":[{
        "action":"replace_text","target":SYSTEM_REL,
        "expected_sha256":result["system_definition"]["sha256_before"],
        "old_text":old_line,"new_text":"","expected_matches":1
    }]}
    report_path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="a31-wvkprov-plan-") as tmp:
        plan_path=Path(tmp)/"plan.json"
        plan_path.write_text(json.dumps(plan))
        try:
            txn=tx.execute(plan_path,vendor,system,txn_report,backup_dir,True)
            result["changes"]=[{"action":"remove_duplicate_system_ext_prefix","file":SYSTEM_REL,
                                "line":sys_rows[0]["line"],"before_sha256":result["system_definition"]["sha256_before"],
                                "after_sha256":file_sha(sys_path)}]
            after=pca.audit(system,compare_roots=[vendor])
            still_duplicate=KEY in after["duplicate_prefix_keys"]
            still_conflicting=KEY in after["conflicting_prefix_contexts"]
            result["post_audit"]={"duplicate":still_duplicate,"conflicting":still_conflicting,
                                  "parse_errors":len(after["parse_errors"])}
            result["transaction_report"]=str(txn_report)
            result["backup_dir"]=str(backup_dir)
            if still_duplicate or still_conflicting:
                tx.rollback(txn_report,system,backup_dir)
                result["status"]="POSTCHECK_FAILED_ROLLED_BACK"
                result["rollback"]="executed"
                result["changes"]=[]
                result["reason"]="Targeted duplicate remained after patch; original file restored."
                report_path.write_text(json.dumps(result,indent=2)+"\n")
                return 2
            result["status"]="PATCHED"
            result["rollback"]="available"
            result["reason"]="Removed only the duplicated system_ext prefix; vendor definition and service were left untouched."
        except Exception as exc:
            result["status"]="FAILED"
            result["reason"]=str(exc)
            result["transaction_report"]=str(txn_report) if txn_report.exists() else None
            report_path.write_text(json.dumps(result,indent=2)+"\n")
            return 2
    report_path.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({"status":result["status"],"changes":len(result["changes"]),
                      "backup_dir":str(backup_dir),"report":str(report_path)},indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())

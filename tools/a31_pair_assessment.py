#!/usr/bin/env python3
"""Read-only A31 vendor/GSI pair assessment with explicit evidence boundaries."""
from __future__ import annotations
import argparse, hashlib, json, re, subprocess, xml.etree.ElementTree as ET
from pathlib import Path

WATCH = {
    "netbpfload", "netd.o", "netd@funcs.o", "libservice-connectivity.so",
    "libnetd_updatable.so", "libc.so", "libc64.so", "platform.xml", "netd.rc",
}
def digest(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def properties(root: Path):
    out={}
    for p in root.rglob("*.prop"):
        try:
            resolved=p.resolve(strict=True)
            if not resolved.is_relative_to(root) or not resolved.is_file(): continue
            for no,line in enumerate(resolved.read_text(errors="replace").splitlines(),1):
                line=line.strip()
                if not line or line.startswith("#") or "=" not in line: continue
                k,v=line.split("=",1)
                out.setdefault(k.strip(),[]).append({"file":p.relative_to(root).as_posix(),"line":no,"value":v.strip()})
        except OSError: pass
    return out

def first(props, key):
    values=props.get(key,[])
    return values[0]["value"] if values else None

def elf_metadata(path: Path):
    result={"sha256":digest(path),"size":path.stat().st_size}
    try:
        p=subprocess.run(["readelf","-h","-n",str(path)],capture_output=True,text=True,timeout=20)
        if p.returncode==0:
            m=re.search(r"Machine:\s*(.+)",p.stdout)
            b=re.search(r"Build ID:\s*([0-9a-fA-F]+)",p.stdout)
            result["machine"]=m.group(1).strip() if m else None
            result["build_id"]=b.group(1) if b else None
        else: result["readelf_error"]=(p.stderr or p.stdout).strip()[:500]
    except (OSError,subprocess.TimeoutExpired) as e: result["readelf_error"]=str(e)
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--vendor-root",required=True,type=Path)
    ap.add_argument("--system-root",required=True,type=Path)
    ap.add_argument("--target-model",default="SM-A315F")
    ap.add_argument("--kernel",default="4.14.186")
    ap.add_argument("--kernel-bpf-backport",default="5.4",
                    help="Reported BPF backport baseline; operator-supplied unless independently verified")
    ap.add_argument("--kernel-evidence",default="operator_supplied_unverified",
                    choices=("operator_supplied_unverified","source_verified","device_verified"))
    ap.add_argument("--kernel-test-status",default="not_tested",
                    choices=("not_tested","openwrt_only","android_device_tested"))
    ap.add_argument("--reference-kernel",default="4.14.357",
                    help="Separate OpenWrt/reference kernel; not the Android target kernel")
    ap.add_argument("--reference-kernel-bpf-backport",default="5.15",
                    help="Reported BPF baseline on the separate reference kernel")
    ap.add_argument("--reference-kernel-test-status",default="openwrt_only",
                    choices=("not_tested","openwrt_only","android_device_tested"))
    ap.add_argument("--report",required=True,type=Path)
    a=ap.parse_args()
    v=a.vendor_root.resolve(strict=True); s=a.system_root.resolve(strict=True)
    vp=properties(v); sp=properties(s)
    sdk=first(sp,"ro.build.version.sdk")
    vndk=first(vp,"ro.vndk.version")
    vendor_fp=first(vp,"ro.vendor.build.fingerprint") or first(vp,"ro.build.fingerprint")
    sys_fp=first(sp,"ro.build.fingerprint")
    model_tokens=re.findall(r"A315[A-Z]",vendor_fp or "",re.I)
    vendor_variant=model_tokens[-1].upper() if model_tokens else None
    target_variant=a.target_model.upper().replace("SM-","")
    variant_mismatch=bool(vendor_variant and vendor_variant != target_variant)
    try: sdk_num=int(sdk) if sdk else None
    except ValueError: sdk_num=None
    try: vndk_num=int(vndk) if vndk else None
    except ValueError: vndk_num=None

    mapping_dir=s/"system/etc/selinux/mapping"
    mapping_files=sorted(p.name for p in mapping_dir.glob("*.cil") if p.is_file()) if mapping_dir.is_dir() else []
    vendor_policy_version_file=v/"etc/selinux/plat_sepolicy_vers.txt"
    vendor_policy_version=None
    if vendor_policy_version_file.is_file():
        vendor_policy_version=vendor_policy_version_file.read_text(errors="replace").strip()
    required_mapping=(vendor_policy_version.split(".")[0]+".0.cil") if vendor_policy_version and re.fullmatch(r"\d+(?:\.0)?",vendor_policy_version) else None
    mapping_present=required_mapping in mapping_files if required_mapping else None

    apex_root=s/"system/apex"
    apex_files=[]
    if apex_root.is_dir():
        for p in sorted(apex_root.iterdir()):
            if p.is_file() and (p.name.endswith(".apex") or p.name.endswith(".capex") or "_compressed.apex" in p.name):
                apex_files.append(p.name)
    vndk_apex=any(x=="com.android.vndk.v31.apex" for x in apex_files)
    vndk_apex_versions=sorted({int(m.group(1)) for x in apex_files
                               if (m:=re.fullmatch(r"com\.android\.vndk\.v(\d+)\.apex",x))})
    vndk32_apex_present="com.android.vndk.v32.apex" in apex_files
    vendor_vndk_apex_name=f"com.android.vndk.v{vndk_num}.apex" if vndk_num is not None else None
    vendor_vndk_apex_present=(vendor_vndk_apex_name in apex_files) if vendor_vndk_apex_name else None
    compressed_apex=[x for x in apex_files if x.endswith(".capex") or "_compressed.apex" in x]

    watch_files=[]
    for root,label in ((s,"system"),(v,"vendor")):
        for p in root.rglob("*"):
            if p.is_symlink() or not p.is_file() or p.name not in WATCH: continue
            rel=p.relative_to(root).as_posix()
            row={"tree":label,"path":rel}
            if p.suffix==".so" or p.name in ("netbpfload","libc.so","libc64.so"):
                row.update(elf_metadata(p))
            else:
                row.update({"sha256":digest(p),"size":p.stat().st_size})
            if p.name in ("libc.so","libc64.so"):
                try: row["contains_epoll_pwait2_symbol_text"]=b"epoll_pwait2" in p.read_bytes()
                except OSError: pass
            watch_files.append(row)

    fstab=[]
    for p in v.rglob("fstab*"):
        if p.is_symlink() or not p.is_file(): continue
        try:
            for no,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                cols=line.split()
                if len(cols)>=3 and cols[1] in ("/product","/system_ext","/vendor"):
                    fstab.append({"file":p.relative_to(v).as_posix(),"line":no,"entry":line.strip(),"decision":"review_only",
                                  "reason":"Requires exact target super LP metadata; absence of a directory in system.img does not prove the logical partition is absent."})
        except OSError: pass

    default0=[]
    for p in v.rglob("*.xml"):
        if p.is_symlink() or not p.is_file() or "vintf" not in str(p).lower(): continue
        try:
            text=p.read_text(errors="replace")
            if "<instance>default0</instance>" in text:
                default0.append({"file":p.relative_to(v).as_posix(),"count":text.count("<instance>default0</instance>"),
                                 "decision":"review_only","reason":"Historical fix was recorded on a ColorOS17 source build; One UI9.5 service expectations must be checked before removal."})
        except OSError: pass

    media_refs=[]
    for p in s.rglob("build.prop"):
        if p.is_symlink() or not p.is_file(): continue
        try:
            for no,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                if line.strip()=="media.settings.xml=/vendor/etc/media_profiles_vendor.xml":
                    media_refs.append({"file":p.relative_to(s).as_posix(),"line":no})
        except OSError: pass

    platform_groups=[]
    for p in s.rglob("platform.xml"):
        if p.is_symlink() or not p.is_file(): continue
        try:
            root=ET.parse(p).getroot()
            for group in root.findall(".//group"):
                gid=group.get("gid","")
                if gid.startswith("vendor_"):
                    platform_groups.append({"file":p.relative_to(s).as_posix(),"gid":gid})
        except (ET.ParseError,OSError): pass

    netd_reboot=[]
    for p in s.rglob("netd.rc"):
        if p.is_symlink() or not p.is_file(): continue
        try:
            for no,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                if "reboot_on_failure" in line:
                    netd_reboot.append({"file":p.relative_to(s).as_posix(),"line":no,"text":line.strip()})
        except OSError: pass

    wvkprov_evidence=[]
    wvkprov_files=[]
    text_suffixes={".cil",".rc",".xml",".prop",".txt"}
    for root,label in ((s,"system"),(v,"vendor")):
        for p in root.rglob("*"):
            if p.is_symlink() or not p.is_file(): continue
            rel=p.relative_to(root).as_posix()
            if "wvkprov" in p.name.lower():
                row={"tree":label,"file":rel,"size":p.stat().st_size,"sha256":digest(p)}
                if p.suffix==".so": row.update(elf_metadata(p))
                wvkprov_files.append(row)
            if "property_context" not in p.name.lower() and p.suffix not in text_suffixes:
                continue
            try:
                for no,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                    if "wvkprov" in line.lower():
                        pos=line.lower().find("wvkprov")
                        snippet=line.strip()[max(0,pos-180):pos+420]
                        wvkprov_evidence.append({"tree":label,"file":rel,"line":no,"text":snippet})
            except OSError: pass

    wvkprov_services=[]
    for p in v.rglob("*.rc"):
        if p.is_symlink() or not p.is_file(): continue
        try:
            for no,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                match=re.match(r"\s*service\s+vendor\.wvkprov_server_hal\s+(\S+)",line)
                if not match: continue
                command=match.group(1)
                row={"file":p.relative_to(v).as_posix(),"line":no,"command":command,"binary_present":False}
                if command.startswith("/vendor/"):
                    candidate=v/command[len("/vendor/"):]
                    try:
                        resolved=candidate.resolve(strict=True)
                        if resolved.is_relative_to(v) and resolved.is_file():
                            row.update({"binary_present":True,"binary_path":resolved.relative_to(v).as_posix(),
                                        "binary_sha256":digest(resolved),"binary_size":resolved.stat().st_size})
                    except OSError: pass
                wvkprov_services.append(row)
        except OSError: pass

    review=[]
    if variant_mismatch:
        review.append({"id":"vendor_variant_mismatch","severity":"high","evidence":{"target":a.target_model,"vendor_fingerprint":vendor_fp,"vendor_variant":vendor_variant},
                       "action":"Do not transplant A315G-only binary offsets or assume vendor equivalence; verify A315F modem, VINTF, HAL, partition and policy data."})
    if sdk_num and vndk_num and sdk_num>vndk_num:
        if vendor_vndk_apex_present:
            severity="medium"
            action="The matching Vendor VNDK APEX is present; verify its payload contents, linker namespace search paths and Vendor DT_NEEDED/SONAME/symbol resolution. SDK/VNDK difference alone is not proof of failure."
        else:
            severity="high"
            action="The matching Vendor VNDK APEX was not found in the System APEX inventory; verify whether the required snapshot is supplied by a legacy directory or another APEX before concluding incompatibility."
        review.append({"id":"system_sdk_vs_vendor_vndk_gap","severity":severity,
                       "evidence":{"system_sdk":sdk_num,"vendor_vndk":vndk_num,
                                   "required_vndk_apex":vendor_vndk_apex_name,
                                   "vndk_apex_present":vendor_vndk_apex_present},
                       "action":action})
    if sdk_num and sdk_num>=37 and a.kernel.startswith("4.14"):
        review.append({"id":"android17_kernel_bpf_compatibility","severity":"review_required",
                       "evidence":{"sdk":sdk_num,"kernel_base":a.kernel,
                                   "reported_bpf_backport":a.kernel_bpf_backport,
                                   "kernel_evidence":a.kernel_evidence,
                                   "kernel_test_status":a.kernel_test_status},
                       "action":"Do not infer BPF capability from the 4.14 base version alone. Reported BPF 5.4 support must be verified against the exact A31 Android kernel source/config/patches; do not infer capabilities from the 4.14 base version. Run the actual System BPF objects through that kernel's verifier. Check epoll_pwait2 syscall support separately; a BPF backport does not imply syscall 441 was backported."})
        if a.kernel_evidence=="operator_supplied_unverified":
            review.append({"id":"kernel_bpf_backport_unverified","severity":"medium",
                           "evidence":{"reported_bpf_backport":a.kernel_bpf_backport,
                                       "kernel_test_status":a.kernel_test_status},
                           "action":"Target A31 Android BPF 5.4 is reported but not yet source/device verified. Keep it as an explicit lead, not a verified runtime capability."})
    if a.reference_kernel:
        review.append({"id":"openwrt_kernel_reference_not_android_proof","severity":"info",
                       "evidence":{"kernel":a.reference_kernel,
                                   "reported_bpf_backport":a.reference_kernel_bpf_backport,
                                   "test_status":a.reference_kernel_test_status},
                       "action":"This is a separate reference kernel. OpenWrt-only testing does not establish compatibility of the A31 Android boot kernel."})
    if required_mapping and not mapping_present:
        review.append({"id":"selinux_mapping_missing","severity":"high","evidence":{"vendor_policy_version":vendor_policy_version,"required_mapping":required_mapping,"system_mapping_files":mapping_files},
                       "action":"Do not copy mappings blindly; validate split-policy inputs and secilc compilation."})
    if compressed_apex:
        review.append({"id":"compressed_apex_present","severity":"high","evidence":{"files":compressed_apex},
                       "action":"Inspect CAPEX payload/signatures and apexd support; only unpack/repack when exact package and signature conditions are understood."})
    if any(not x["binary_present"] for x in wvkprov_services):
        review.append({"id":"wvkprov_service_binary_missing","severity":"high","evidence":{"services":wvkprov_services},
                       "action":"The vendor init RC declares the Widevine key-provisioning service but its command path did not resolve to a regular in-vendor executable; verify the symlink/partition payload before device testing."})
    if default0:
        review.append({"id":"vintf_c2_default0_candidate","severity":"medium","evidence":{"files":default0},
                       "action":"Cross-check service rc, manifest and GSI codec clients before considering the historical default0 removal."})
    if fstab:
        review.append({"id":"fstab_logical_mounts","severity":"medium","evidence":{"entries":fstab},
                       "action":"No fstab edits without lpdump/block mapping from the exact target super image."})
    if platform_groups:
        review.append({"id":"platform_xml_vendor_gids","severity":"medium","evidence":{"groups":platform_groups},
                       "action":"Compare each gid with target vendor passwd/group and Android parser behavior; remove only proven unknown groups."})
    if not media_refs:
        review.append({"id":"media_profiles_vendor_copy","severity":"info","evidence":{"gsi_references":0},
                       "action":"Not applicable: no exact GSI property reference to media_profiles_vendor.xml was found; no copy made."})

    report={
      "schema":"a31-vendor-gsi-pair-assessment-v1",
      "target":{"model":a.target_model,"kernel":a.kernel,
                "reported_bpf_backport":a.kernel_bpf_backport,
                "kernel_evidence":a.kernel_evidence,
                "kernel_test_status":a.kernel_test_status},
      "kernel_reference":{"kernel":a.reference_kernel,
                           "reported_bpf_backport":a.reference_kernel_bpf_backport,
                           "test_status":a.reference_kernel_test_status,
                           "role":"separate_reference_not_android_target"},
      "system":{"sdk":sdk,"fingerprint":sys_fp,"vndk":first(sp,"ro.vndk.version"),
                "property_file_count":len({x["file"] for rows in sp.values() for x in rows}),
                "build_property_files":sorted({x["file"] for rows in sp.values() for x in rows})},
      "vendor":{"fingerprint":vendor_fp,"vndk":vndk,"api_level":first(vp,"ro.vendor.api_level"),"variant_detected":vendor_variant,
                "property_file_count":len({x["file"] for rows in vp.values() for x in rows}),
                "build_property_files":sorted({x["file"] for rows in vp.values() for x in rows})},
      "variant_mismatch":variant_mismatch,
      "system_sdk_vs_vendor_vndk":{"system_sdk":sdk_num,"vendor_vndk":vndk_num,"gap":sdk_num-vndk_num if sdk_num is not None and vndk_num is not None else None,"classification":"review_only"},
      "selinux":{"vendor_plat_sepolicy_vers":vendor_policy_version,"required_mapping":required_mapping,"mapping_present":mapping_present,"mapping_files":mapping_files},
      "apex":{"count":len(apex_files),"files":apex_files,"compressed":compressed_apex,
               "vndk_v31_apex_present":vndk_apex,
               "vndk_apex_versions_present":vndk_apex_versions,
               "vndk_v32_apex_present":vndk32_apex_present,
               "vndk_v32_role":"not_required_for_vendor_vndk_31; compatibility payload for Vendor VNDK 32 devices",
               "vendor_vndk_apex_name":vendor_vndk_apex_name,
               "vendor_vndk_apex_present":vendor_vndk_apex_present},
      "kernel_sensitive_files":watch_files,
      "fstab_logical_mounts":fstab,
      "vintf_default0_candidates":default0,
      "media_profiles_gsi_references":media_refs,
      "unknown_vendor_platform_gids":platform_groups,
      "netd_reboot_on_failure":netd_reboot,
      "wvkprov_evidence":wvkprov_evidence,
      "wvkprov_files":wvkprov_files,
      "wvkprov_services":wvkprov_services,
      "review_candidates":review,
      "automatic_mutations":[],
      "boot_compatibility":"NOT_ASSESSED",
      "flash_readiness":"NOT_ASSESSED",
      "limitations":["Static inventory only; no boot test or runtime HAL registration test.","ELF metadata and hashes do not establish ABI compatibility.","No BPF verifier execution or syscall test was performed.","Target profile SM-A315F and historical donor records SM-A315G are not interchangeable without device evidence."]
    }
    a.report.parent.mkdir(parents=True,exist_ok=True)
    a.report.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"status":"REVIEW_REQUIRED","system_sdk":sdk,"vendor_vndk":vndk,"vendor_variant":vendor_variant,
                      "variant_mismatch":variant_mismatch,"review_candidates":len(review),"watch_files":len(watch_files),
                      "apex_count":len(apex_files),"report":str(a.report)},indent=2))
if __name__=="__main__": main()

#!/usr/bin/env python3
"""Compile Android split SELinux CIL with the AOSP init/releasetools argument model.

Diagnostic only: this tool never edits either source tree. A successful compile
proves that this host secilc accepted the selected CIL set; it does not prove
that the target kernel can load the policy or that runtime AVC behavior works.
"""
from __future__ import annotations
import argparse, hashlib, json, shutil, subprocess, tempfile, time
from pathlib import Path
import xml.etree.ElementTree as ET


def digest(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()


def read_kernel_policy_version(system: Path):
    vintf=system/"system/etc/vintf"
    candidates=[vintf/"compatibility_matrix.device.xml"]
    if vintf.is_dir():
        candidates.extend(sorted(vintf.glob("compatibility_matrix*.xml")))
    seen=set()
    for p in candidates:
        if p in seen or not p.is_file() or p.is_symlink(): continue
        seen.add(p)
        try:
            root=ET.parse(p).getroot()
            for node in root.iter():
                if node.tag.split("}")[-1] == "kernel-sepolicy-version" and node.text and node.text.strip():
                    return node.text.strip(),p
        except (ET.ParseError,OSError):
            continue
    return None,None


def build_inputs(system: Path, vendor: Path):
    kernel_version,fcm=read_kernel_policy_version(system)
    version_file=vendor/"etc/selinux/plat_sepolicy_vers.txt"
    if not version_file.is_file():
        raise FileNotFoundError(f"missing vendor plat sepolicy version: {version_file}")
    vendor_version=version_file.read_text().strip()
    if not vendor_version or any(c not in "0123456789." for c in vendor_version):
        raise ValueError(f"invalid vendor plat sepolicy version: {vendor_version!r}")
    required=[
        system/"system/etc/selinux/plat_sepolicy.cil",
        system/"system/etc/selinux/mapping"/f"{vendor_version}.cil",
        vendor/"etc/selinux/vendor_sepolicy.cil",
        vendor/"etc/selinux/plat_pub_versioned.cil",
    ]
    missing=[str(p) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError("missing required split-policy inputs: "+", ".join(missing))
    optional=[
        system/"system/etc/selinux/mapping"/f"{vendor_version}.compat.cil",
        system/"system/system_ext/etc/selinux/system_ext_sepolicy.cil",
        system/"system/system_ext/etc/selinux/mapping"/f"{vendor_version}.cil",
        system/"system/product/etc/selinux/product_sepolicy.cil",
        system/"system/product/etc/selinux/mapping"/f"{vendor_version}.cil",
        system/"odm/etc/selinux/odm_sepolicy.cil",
        vendor/"etc/selinux/odm_sepolicy.cil",
    ]
    selected=required+[p for p in optional if p.is_file() and not p.is_symlink()]
    return kernel_version,vendor_version,fcm,selected


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--system-root",required=True,type=Path)
    ap.add_argument("--vendor-root",required=True,type=Path)
    ap.add_argument("--report",required=True,type=Path)
    ap.add_argument("--secilc",default="secilc")
    ap.add_argument("--timeout",type=int,default=600)
    ap.add_argument("--kernel-policy-max",type=int,default=None,
                    help="Verified target kernel SELinux policy maximum; used when the GSI matrix omits the kernel policy version.")
    args=ap.parse_args()
    if args.kernel_policy_max is not None and args.kernel_policy_max < 1:
        ap.error("--kernel-policy-max must be a positive integer")
    system=args.system_root.resolve(strict=True); vendor=args.vendor_root.resolve(strict=True)
    report_path=args.report
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report={"schema":"a31-split-sepolicy-compile-audit-v1","system_root":str(system),
            "vendor_root":str(vendor),"secilc":args.secilc,"status":"INCOMPLETE",
            "policy_files":[],"command":[],"returncode":None,"stdout":"","stderr":""}
    binary=shutil.which(args.secilc) if "/" not in args.secilc else args.secilc
    if not binary or not Path(binary).is_file():
        report["reason"]="secilc executable was not found"
        report_path.write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps({"status":report["status"],"reason":report["reason"]},indent=2))
        return 2
    version_probe=subprocess.run([binary,"--version"],capture_output=True,text=True)
    report["host_secilc_version"]=(version_probe.stdout+version_probe.stderr).strip()[:1000]
    try:
        matrix_version,vendor_version,fcm,files=build_inputs(system,vendor)
        if matrix_version is not None and args.kernel_policy_max is not None and int(matrix_version) > args.kernel_policy_max:
            report.update({"matrix_kernel_sepolicy_version":matrix_version,
                           "kernel_policy_max_version":args.kernel_policy_max,
                           "vendor_plat_sepolicy_version":vendor_version,
                           "reason":f"GSI matrix requires kernel sepolicy {matrix_version}, above verified target maximum {args.kernel_policy_max}.",
                           "status":"INCOMPATIBLE_MATRIX_REQUIREMENT"})
            report_path.write_text(json.dumps(report,indent=2)+"\\n")
            print(json.dumps({"status":report["status"],"reason":report["reason"]},indent=2))
            return 2
        if matrix_version is None and args.kernel_policy_max is None:
            raise FileNotFoundError("no kernel-sepolicy-version found in system/etc/vintf compatibility matrix and no verified --kernel-policy-max supplied")
        kernel_version=str(args.kernel_policy_max) if args.kernel_policy_max is not None else matrix_version
    except (OSError,ValueError) as exc:
        report["reason"]=str(exc)
        report_path.write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps({"status":report["status"],"reason":report["reason"]},indent=2))
        return 2
    report["kernel_sepolicy_version"]=kernel_version
    report["matrix_kernel_sepolicy_version"]=matrix_version
    report["kernel_policy_max_version"]=args.kernel_policy_max
    report["kernel_version_source"]=str(fcm) if fcm else None
    if matrix_version is None:
        report["kernel_version_selection"]="verified_target_kernel_max_fallback"
        report["matrix_requirement"]="not_declared_in_GSI_vintf_inventory"
    else:
        report["kernel_version_selection"]="GSI_matrix_requirement" if args.kernel_policy_max is None else "verified_target_kernel_max_after_matrix_bound_check"
    report["vendor_plat_sepolicy_version"]=vendor_version
    report["policy_files"]=[{"path":str(p),"sha256":digest(p),"size":p.stat().st_size} for p in files]
    with tempfile.TemporaryDirectory(prefix="a31-sepolicy-compile-") as tmp:
        output=Path(tmp)/"compiled_sepolicy"
        cmd=[binary,"-m","-M","true","-G","-N","-c",kernel_version,
             "-o",str(output),"-f","/dev/null"]+[str(p) for p in files]
        report["command"]=cmd
        started=time.monotonic()
        try:
            proc=subprocess.run(cmd,capture_output=True,text=True,timeout=args.timeout)
            report["elapsed_seconds"]=round(time.monotonic()-started,3)
            report["returncode"]=proc.returncode
            report["stdout"]=proc.stdout[-40000:]
            report["stderr"]=proc.stderr[-40000:]
            report["output_policy_size"]=output.stat().st_size if output.is_file() else 0
            if proc.returncode==0 and report["output_policy_size"]>0:
                report["status"]="PASS"
                report["reason"]="AOSP-style split CIL compilation completed successfully on the host at the selected kernel policy version; this is not a device boot/runtime proof."
            else:
                report["status"]="FAIL"
                report["reason"]="secilc returned non-zero or did not produce a policy binary."
        except subprocess.TimeoutExpired as exc:
            report["elapsed_seconds"]=round(time.monotonic()-started,3)
            report["status"]="TIMEOUT"
            report["reason"]=f"secilc exceeded {args.timeout}s"
            report["stdout"]=str(exc.stdout or "")[-40000:]
            report["stderr"]=str(exc.stderr or "")[-40000:]
    report_path.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"status":report["status"],"kernel_sepolicy_version":kernel_version,
                      "vendor_plat_version":vendor_version,"policy_files":len(files),
                      "returncode":report["returncode"],"output_policy_size":report.get("output_policy_size",0),
                      "report":str(report_path)},indent=2))
    return 0 if report["status"]=="PASS" else 2


if __name__=="__main__":
    raise SystemExit(main())

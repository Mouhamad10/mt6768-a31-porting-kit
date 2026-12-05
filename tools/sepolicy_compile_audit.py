#!/usr/bin/env python3
"""Compile Android split SELinux CIL and compare policy version with target kernel.

Exact mode uses kernel-sepolicy-version from the system FCM, following the
AOSP releasetools/init argument model. If a system-only GSI omits the required
device FCM, an explicit fallback can compile at the target kernel's maximum
policy version; that result is labelled ASSUMED, never as an exact FCM compile.
This tool never edits either source tree.
"""
from __future__ import annotations
import argparse, hashlib, json, re, shutil, subprocess, tempfile, time
from pathlib import Path
import xml.etree.ElementTree as ET


def digest(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()


def read_kernel_policy_version(system: Path, vendor: Path):
    roots=[
        system/"system/etc/vintf",
        system/"system/product/etc/vintf",
        system/"system/system_ext/etc/vintf",
        system/"odm/etc/vintf",
        vendor/"etc/vintf",
        vendor/"odm/etc/vintf",
    ]
    candidates=[]
    for root in roots:
        if root.is_dir():
            candidates.extend(sorted(root.rglob("*.xml")))
    scanned=[]
    for p in candidates:
        if p.is_symlink() or not p.is_file(): continue
        scanned.append(str(p))
        try:
            root=ET.parse(p).getroot()
            node=root.find("sepolicy/kernel-sepolicy-version")
            if node is not None and node.text and node.text.strip():
                return node.text.strip(),p,scanned
        except (ET.ParseError,OSError):
            continue
    return None,None,scanned


def build_inputs(system: Path, vendor: Path, fallback_kernel_policy_version=None):
    kernel_version,fcm,scanned=read_kernel_policy_version(system,vendor)
    assumed=False
    if not kernel_version:
        if fallback_kernel_policy_version is None:
            sample=", ".join(scanned[:12])
            raise FileNotFoundError("no kernel-sepolicy-version found in VINTF XML; scanned: "+sample)
        kernel_version=str(fallback_kernel_policy_version)
        assumed=True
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
    return kernel_version,vendor_version,fcm,selected,assumed,scanned



def scan_cil_features(files):
    """Inventory declared and actively referenced SELinux extended-permission features."""
    found = {
        "nlmsg_xperm": False,
        "ioctl_xperm": False,
        "netlink_xperm_policycap": False,
        "nlmsg_token_count": 0,
        "xperm_rule_count": 0,
        "active_nlmsg_xperm_rule_count": 0,
        "unclassified_xperm_rule_count": 0,
    }
    evidence = []
    sources = []
    permission_pattern = re.compile(
        r"[(]\s*permissionx\s+([^\s()]+)\s+[(]\s*(nlmsg|ioctl)\b",
        re.S,
    )
    policycap_pattern = re.compile(r"[(]\s*policycap\s+netlink_xperm\b")
    rule_pattern = re.compile(
        r"[(]\s*(allowx|auditallowx|dontauditx|neverallowx)\s+"
        r"([^\s()]+)\s+([^\s()]+)\s+([^\s()]+)\s+([^\s()]+)\s*[)]",
    )
    inline_nlmsg_rule_pattern = re.compile(
        r"[(]\s*(allowx|auditallowx|dontauditx|neverallowx)\s+"
        r"([^\s()]+)\s+([^\s()]+)\s+([^\s()]+)\s+[(]\s*nlmsg\b",
        re.S,
    )
    nlmsg_token_pattern = re.compile(r"(?<![A-Za-z0-9_])nlmsg(?![A-Za-z0-9_])")

    for path in files:
        try:
            source = path.read_text(errors="replace")
        except OSError:
            continue
        # CIL comments begin with ';'. Preserve newlines for stable line evidence.
        source = re.sub(r";[^\n]*", "", source)
        sources.append((path, source))

    # Declarations and references may be split across plat/vendor/system_ext CIL.
    permission_kinds = {}
    for path, source in sources:
        for match in permission_pattern.finditer(source):
            name, kind = match.group(1), match.group(2)
            permission_kinds[name] = kind
            key = "nlmsg_xperm" if kind == "nlmsg" else "ioctl_xperm"
            found[key] = True
            line = source.count("\n", 0, match.start()) + 1
            evidence.append({"path": str(path), "line": line, "feature": key, "permissionx": name})

    for path, source in sources:
        for match in policycap_pattern.finditer(source):
            found["netlink_xperm_policycap"] = True
            line = source.count("\n", 0, match.start()) + 1
            evidence.append({"path": str(path), "line": line, "feature": "netlink_xperm_policycap"})

        for match in rule_pattern.finditer(source):
            rule, source_type, target_type, class_name, permissionx_id = match.groups()
            kind = permission_kinds.get(permissionx_id)
            if kind is None:
                kind = permission_kinds.get(permissionx_id.split(".")[-1])
            found["xperm_rule_count"] += 1
            if kind == "nlmsg":
                found["active_nlmsg_xperm_rule_count"] += 1
            elif kind is None:
                found["unclassified_xperm_rule_count"] += 1
            line = source.count("\n", 0, match.start()) + 1
            evidence.append({
                "path": str(path), "line": line, "feature": "xperm_rule",
                "rule": rule, "permissionx": permissionx_id, "kind": kind,
            })

        for match in inline_nlmsg_rule_pattern.finditer(source):
            found["active_nlmsg_xperm_rule_count"] += 1
            line = source.count("\n", 0, match.start()) + 1
            evidence.append({
                "path": str(path), "line": line, "feature": "inline_nlmsg_xperm_rule",
                "rule": match.group(1),
            })

        for match in nlmsg_token_pattern.finditer(source):
            found["nlmsg_token_count"] += 1
            line = source.count("\n", 0, match.start()) + 1
            evidence.append({"path": str(path), "line": line, "feature": "nlmsg_token"})
    return {**found, "evidence": evidence}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--system-root",required=True,type=Path)
    ap.add_argument("--vendor-root",required=True,type=Path)
    ap.add_argument("--report",required=True,type=Path)
    ap.add_argument("--secilc",default="secilc")
    ap.add_argument("--timeout",type=int,default=600)
    ap.add_argument("--fallback-kernel-policy-version",type=int)
    ap.add_argument("--target-kernel-policy-max",type=int,default=31)
    ap.add_argument("--target-kernel-nlmsg-xperm",choices=("supported","unsupported","unknown"),default="unknown",
                    help="Whether the exact target kernel implements SELinux netlink_xperm; unknown is diagnostic-only.")
    args=ap.parse_args()
    system=args.system_root.resolve(strict=True); vendor=args.vendor_root.resolve(strict=True)
    report_path=args.report
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report={"schema":"a31-split-sepolicy-compile-audit-v2","system_root":str(system),
            "vendor_root":str(vendor),"secilc":args.secilc,"status":"INCOMPLETE",
            "policy_files":[],"command":[],"returncode":None,"stdout":"","stderr":"",
            "target_kernel_policy_max":args.target_kernel_policy_max,
            "target_kernel_nlmsg_xperm":args.target_kernel_nlmsg_xperm,
            "target_kernel_feature_compatible":None,"cil_features":{},"unsupported_policy_features":[]}
    binary=shutil.which(args.secilc) if "/" not in args.secilc else args.secilc
    if not binary or not Path(binary).is_file():
        report["reason"]="secilc executable was not found"
        report_path.write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps({"status":report["status"],"reason":report["reason"]},indent=2))
        return 2
    # Debian's secilc commonly prints usage (and exits non-zero) for --version.
    # Prefer the installed package version for the system binary; never record
    # an option-usage dump as if it were a compiler version.
    system_secilc=shutil.which("secilc")
    if system_secilc and Path(binary).resolve()==Path(system_secilc).resolve():
        package_probe=subprocess.run(
            ["dpkg-query","-W","-f=${Version}","secilc"],
            capture_output=True,text=True,
        )
        if package_probe.returncode==0 and package_probe.stdout.strip():
            report["host_secilc_version"]=package_probe.stdout.strip()
            report["host_secilc_version_source"]="dpkg-query:secilc"
        else:
            report["host_secilc_version"]="unavailable"
            report["host_secilc_version_source"]="dpkg-query failed"
    else:
        version_probe=subprocess.run([binary,"--version"],capture_output=True,text=True)
        version_text=(version_probe.stdout+version_probe.stderr).strip()
        if version_probe.returncode==0 and version_text and not version_text.lstrip().startswith("Usage:"):
            report["host_secilc_version"]=version_text[:1000]
            report["host_secilc_version_source"]="--version"
        else:
            report["host_secilc_version"]="unavailable"
            report["host_secilc_version_source"]="--version unsupported"
    try:
        kernel_version,vendor_version,fcm,files,assumed,scanned=build_inputs(
            system,vendor,args.fallback_kernel_policy_version)
    except (OSError,ValueError) as exc:
        report["reason"]=str(exc)
        report_path.write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps({"status":report["status"],"reason":report["reason"]},indent=2))
        return 2
    kernel_version_num=int(kernel_version.split(".")[0])
    compatible=kernel_version_num<=args.target_kernel_policy_max
    report["kernel_sepolicy_version"]=kernel_version
    report["kernel_version_source"]=str(fcm) if fcm else "explicit fallback (target-kernel diagnostic)"
    report["kernel_version_assumed"]=assumed
    report["scanned_fcm_files"]=scanned
    report["target_kernel_policy_compatible"]=compatible
    report["vendor_plat_sepolicy_version"]=vendor_version
    report["policy_files"]=[{"path":str(p),"sha256":digest(p),"size":p.stat().st_size} for p in files]
    cil_features=scan_cil_features(files)
    report["cil_features"]=cil_features
    requires_nlmsg_support = cil_features["active_nlmsg_xperm_rule_count"] > 0
    if requires_nlmsg_support and args.target_kernel_nlmsg_xperm=="unsupported":
        report["target_kernel_feature_compatible"]=False
        report["unsupported_policy_features"].append("active_nlmsg_xperm_rule")
    elif args.target_kernel_nlmsg_xperm=="supported":
        report["target_kernel_feature_compatible"]=True
    elif (args.target_kernel_nlmsg_xperm=="unsupported" and not requires_nlmsg_support
          and cil_features["unclassified_xperm_rule_count"] == 0):
        # The target kernel lacks netlink_xperm, but a declaration/policycap
        # alone does not require the feature. The A31 4.14 policy loader logs
        # unknown policycap bits; it does not reject the policy for that bit.
        # Only active nlmsg allowx rules (or unclassified xperm rules) block.
        report["target_kernel_feature_compatible"]=True
    elif (not requires_nlmsg_support and cil_features["unclassified_xperm_rule_count"] == 0
          and not cil_features["netlink_xperm_policycap"]
          and not cil_features["nlmsg_xperm"] and cil_features["nlmsg_token_count"] == 0):
        report["target_kernel_feature_compatible"]=True
    else:
        report["target_kernel_feature_compatible"]=None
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
                if not compatible:
                    report["status"]="TARGET_KERNEL_INCOMPATIBLE"
                    report["reason"]=f"Policy version {kernel_version} exceeds A31 kernel maximum {args.target_kernel_policy_max}."
                elif report["target_kernel_feature_compatible"] is False:
                    report["status"]="TARGET_KERNEL_FEATURE_INCOMPATIBLE"
                    report["reason"]="Active CIL nlmsg extended-permission rules require netlink_xperm, which the exact target kernel does not implement."
                elif report["target_kernel_feature_compatible"] is None:
                    report["status"]="TARGET_KERNEL_FEATURE_UNVERIFIED"
                    report["reason"]="An xperm rule could not be classified as ioctl or nlmsg; target-kernel compatibility remains unverified."
                elif assumed:
                    report["status"]="PASS_ASSUMED_POLICY_VERSION"
                    report["reason"]="CIL compiled at explicit target-kernel fallback version; exact FCM version is absent."
                else:
                    report["status"]="PASS"
                    report["reason"]="Exact FCM version split CIL compilation completed successfully on the host."
            else:
                report["status"]="FAIL_ASSUMED_POLICY_VERSION" if assumed else "FAIL"
                report["reason"]="secilc returned non-zero or did not produce a policy binary."
        except subprocess.TimeoutExpired as exc:
            report["elapsed_seconds"]=round(time.monotonic()-started,3)
            report["status"]="TIMEOUT"
            report["reason"]=f"secilc exceeded {args.timeout}s"
            report["stdout"]=str(exc.stdout or "")[-40000:]
            report["stderr"]=str(exc.stderr or "")[-40000:]
    report_path.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"status":report["status"],"kernel_sepolicy_version":kernel_version,
                      "kernel_version_assumed":assumed,"target_kernel_policy_max":args.target_kernel_policy_max,
                      "target_kernel_nlmsg_xperm":args.target_kernel_nlmsg_xperm,
                      "target_kernel_feature_compatible":report["target_kernel_feature_compatible"],
                      "unclassified_xperm_rule_count":report["cil_features"].get("unclassified_xperm_rule_count",0),
                      "unsupported_policy_features":report["unsupported_policy_features"],
                      "vendor_plat_version":vendor_version,"policy_files":len(files),
                      "returncode":report["returncode"],"output_policy_size":report.get("output_policy_size",0),
                      "report":str(report_path)},indent=2))
    return 0 if report["status"] in ("PASS","PASS_ASSUMED_POLICY_VERSION") else 2


if __name__=="__main__":
    raise SystemExit(main())

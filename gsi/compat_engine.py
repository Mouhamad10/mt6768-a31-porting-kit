#!/usr/bin/env python3
"""Evidence-gated A31 system compatibility audit and safe property recipe."""
import os, re, json, pathlib

ROOT = pathlib.Path(os.environ.get("SYSROOT", "sysroot"))
DENSITY = os.environ.get("LCD_DENSITY", "420")
if not re.fullmatch(r"[1-9][0-9]{2,3}", DENSITY) or not 100 <= int(DENSITY) <= 1000:
    raise ValueError("LCD_DENSITY must be an integer between 100 and 1000")
REPORT = pathlib.Path("compat-report.json")
report = {"device": "Samsung A31 MT6768 / stock vendor Android 12 / kernel 4.14", "stages": [], "changed": [], "warnings": []}

def record(stage, status, details):
    report["stages"].append({"stage": stage, "status": status, "details": details})

def stage1():
    changes = []
    for p in ROOT.rglob("build.prop"):
        try:
            s = p.read_text(errors="replace")
        except OSError:
            continue
        if "ro.sf.lcd_density=" in s:
            ns = re.sub(r"(?m)^ro.sf.lcd_density=.*$", f"ro.sf.lcd_density={DENSITY}", s)
        else:
            ns = s.rstrip() + f"\nro.sf.lcd_density={DENSITY}\n"
        if ns != s:
            try:
                p.write_text(ns)
                changes.append(str(p))
            except OSError as exc:
                report["warnings"].append(f"Unable to update density in {p}: {exc}")
    record("1-base-properties", "applied" if changes else "no-change", {"density": DENSITY, "files": changes})
    report["changed"] += changes

def stage2():
    keys = ("netbpfload", "netd.o", "netd@funcs.o", "libservice-connectivity.so", "libnetd_updatable.so", "bpf")
    ev = [str(p) for p in ROOT.rglob("*") if p.is_file() and any(k in p.name.lower() for k in keys)]
    policy = [str(p) for p in ROOT.rglob("*") if p.is_file() and (p.suffix in (".cil", ".te") or "sepolicy" in p.name.lower())]
    details = {"bpf_candidates": ev, "sepolicy_candidates": policy[:300], "sepolicy_candidate_count": len(policy)}
    record("2-bpf-network", "needs-review" if ev or policy else "not-applicable", details)
    if ev or policy:
        report["warnings"].append("BPF/SELinux candidate files found. Compatibility is audited only; patches require matching Kernel/verifier/policy evidence.")

def stage3():
    found = [str(p) for p in ROOT.rglob("*") if p.is_file() and (p.name.endswith(".capex") or "_compressed.apex" in p.name)]
    ap = [str(p) for p in ROOT.rglob("*") if p.is_file() and p.suffix == ".apex"]
    record("3-apex", "needs-review" if found or ap else "not-applicable", {"compressed_apex": found, "flat_apex": ap[:300], "flat_apex_count": len(ap)})
    if found or ap:
        report["warnings"].append("APEX components inventoried. Do not replace payloads without matching Android release, manifests, signatures and dependency checks.")

def stage4():
    keys = ("oplus", "oppo", "qualcomm", "qti", "soundtrigger", "geocoder", "performance", "composer", "bluetooth")
    found = [str(p) for p in ROOT.rglob("*") if p.is_file() and any(k in p.name.lower() for k in keys)]
    dex = [str(p) for p in ROOT.rglob("*") if p.is_file() and p.suffix in (".dex", ".jar")]
    hal = [str(p) for p in ROOT.rglob("*") if p.is_file() and p.name.endswith(".so") and any(k in p.name.lower() for k in ("hal", "hw", "vendor"))]
    record("4-framework-hal", "needs-review" if found or dex or hal else "not-applicable", {"vendor_framework_candidates": found[:300], "dex_candidates": dex[:300], "hal_library_candidates": hal[:300], "counts": {"vendor": len(found), "dex": len(dex), "hal": len(hal)}})
    if found or dex or hal:
        report["warnings"].append("Framework/HAL candidates inventoried only. System-only image cannot patch vendor/boot; DEX/ELF changes require validated per-ROM patch rules.")

def stage5():
    groups, props, file_count, total = [], [], 0, 0
    selected = ("ro.build.version.sdk", "ro.build.version.release", "ro.product.device", "ro.product.model", "ro.sf.lcd_density", "ro.vndk.version")
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        file_count += 1
        try:
            total += p.stat().st_size
        except OSError:
            pass
        if p.name == "platform.xml":
            try:
                s = p.read_text(errors="replace")
            except OSError:
                continue
            groups.extend({"file": str(p), "gid": m.group(1)} for m in re.finditer(r'<group\s+gid="([^"]+)"', s))
        if p.name == "build.prop":
            try:
                s = p.read_text(errors="replace")
            except OSError:
                continue
            props.extend({"file": str(p), "property": m.group(1), "value": m.group(2)} for m in re.finditer(r"(?m)^([^#\s=]+)=([^\n]*)$", s) if m.group(1) in selected)
    record("5-validation", "audit", {"platform_xml_groups": groups, "properties": props, "tree_bytes": total, "file_count": file_count, "changed_files": report["changed"]})


def stage6():
    """Cross-partition consistency audit for core Android identity/version properties."""
    keys = ("ro.build.version.sdk", "ro.build.version.release", "ro.build.version.security_patch", "ro.vndk.version", "ro.product.device", "ro.product.model", "ro.build.fingerprint")
    values = {k: [] for k in keys}
    parse_errors = []
    for p in ROOT.rglob("build.prop"):
        try:
            lines = p.read_text(errors="replace").splitlines()
        except OSError as exc:
            parse_errors.append({"file": str(p), "error": str(exc)})
            continue
        for line_no, line in enumerate(lines, 1):
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k in values:
                values[k].append({"file": str(p), "line": line_no, "value": v.strip()})
    conflicts = {k: entries for k, entries in values.items() if len({e["value"] for e in entries}) > 1}
    missing = [k for k, entries in values.items() if not entries]
    details = {"property_sources": values, "conflicts": conflicts, "missing_properties": missing, "read_errors": parse_errors}
    record("6-property-consistency", "needs-review" if conflicts or missing or parse_errors else "audit", details)
    if conflicts:
        report["warnings"].append("Core Android properties differ across build.prop files; review partition precedence and compatibility before flashing.")
    if missing:
        report["warnings"].append("Core Android properties are absent from all build.prop files: " + ", ".join(missing))
    if parse_errors:
        report["warnings"].append("Some build.prop files could not be read during consistency audit.")

def main():
    for fn in (stage1, stage2, stage3, stage4, stage5, stage6):
        fn()
    REPORT.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()

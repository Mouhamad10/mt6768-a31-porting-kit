#!/usr/bin/env python3
"""Evidence-gated A31 system compatibility audit and safe property recipe."""
import os, re, json, pathlib

ROOT = pathlib.Path(os.environ.get("SYSROOT", "sysroot")).resolve()
DENSITY = os.environ.get("LCD_DENSITY", "420")
if not re.fullmatch(r"[1-9][0-9]{2,3}", DENSITY) or not 100 <= int(DENSITY) <= 1000:
    raise ValueError("LCD_DENSITY must be an integer between 100 and 1000")
PROFILE_PATH = pathlib.Path(os.environ.get("A31_TARGET_PROFILES", pathlib.Path(__file__).with_name("target_profiles.json")))
TARGET_MODEL = os.environ.get("A31_TARGET_MODEL", "SM-A315F")
try:
    PROFILES = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    TARGET_PROFILE = PROFILES["profiles"][TARGET_MODEL]
except (OSError, KeyError, ValueError, TypeError) as exc:
    PROFILES = {"schema": "unavailable"}
    TARGET_PROFILE = {}
REPORT = pathlib.Path("compat-report.json")
report = {
    "device": "Samsung Galaxy A31 " + TARGET_MODEL + " / MT6768",
    "target_profile": {
        "model": TARGET_MODEL,
        "soc": TARGET_PROFILE.get("soc"),
        "vendor_base": TARGET_PROFILE.get("vendor_base"),
        "kernel_baseline": TARGET_PROFILE.get("kernel_baseline"),
        "system_ext_layout": TARGET_PROFILE.get("system_ext_layout"),
        "system_partition_limit_bytes": TARGET_PROFILE.get("system_partition_limit_bytes"),
        "capacity_verified": TARGET_PROFILE.get("capacity_verified", False),
        "profile_schema": PROFILES.get("schema"),
    },
    "stages": [], "changed": [], "warnings": []
}
if not TARGET_PROFILE:
    report["warnings"].append("Target device profile unavailable; partition layout conclusions are limited.")
elif not TARGET_PROFILE.get("capacity_verified", False):
    report["warnings"].append("Exact target system logical-partition capacity is not verified; output flash-fit must be checked separately.")

def record(stage, status, details):
    report["stages"].append({"stage": stage, "status": status, "details": details})

def stage1():
    """Change density only in the system image's top-level build.prop.

    Never recurse into product/system_ext/vendor/odm build.prop files: those
    are separate property sources with partition-specific precedence.
    """
    changes = []
    candidates = [ROOT / "build.prop", ROOT / "system" / "build.prop"]
    target = None
    unsafe_reason = None
    for candidate in candidates:
        if not candidate.exists() and not candidate.is_symlink():
            continue
        try:
            # GSI contents are untrusted. Reject symlinks in every path
            # component so a crafted build.prop cannot redirect this write
            # outside the extracted tree (the workflow invokes this as root).
            cursor = ROOT
            for component in candidate.relative_to(ROOT).parts:
                cursor = cursor / component
                if cursor.is_symlink():
                    raise ValueError("symlink in system build.prop path: " + str(cursor))
            resolved = candidate.resolve(strict=True)
            if not resolved.is_relative_to(ROOT):
                raise ValueError("system build.prop resolves outside extracted tree")
            if not resolved.is_file():
                raise ValueError("system build.prop is not a regular file")
            target = resolved
            break
        except (OSError, ValueError) as exc:
            unsafe_reason = str(exc)
            break
    if target is None:
        reason = unsafe_reason or "system build.prop not found"
        report["warnings"].append(
            "No safe system build.prop target; density was not modified: " + reason
        )
        record("1-base-properties", "needs-review",
               {"density": DENSITY, "files": [], "reason": reason})
        return
    try:
        s = target.read_text(errors="replace")
        lines = s.splitlines()
        out, seen = [], False
        for line in lines:
            if line.startswith("ro.sf.lcd_density="):
                if not seen:
                    out.append(f"ro.sf.lcd_density={DENSITY}")
                    seen = True
            else:
                out.append(line)
        if not seen:
            out.append(f"ro.sf.lcd_density={DENSITY}")
        ns = "\n".join(out) + "\n"
        if ns != s:
            target.write_text(ns)
            changes.append(str(target))
    except OSError as exc:
        report["warnings"].append(f"Unable to update density in {target}: {exc}")
        record("1-base-properties", "needs-review",
               {"density": DENSITY, "files": [], "error": str(exc)})
        return
    record("1-base-properties", "applied" if changes else "no-change",
           {"density": DENSITY, "target": str(target), "files": changes,
            "scope": "single system build.prop; other partition properties untouched"})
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
    """Check global System properties while respecting partition-scoped Android identities."""
    global_keys = (
        "ro.build.version.sdk",
        "ro.build.version.release",
        "ro.build.version.security_patch",
    )
    legacy_partition_keys = (
        "ro.product.device",
        "ro.product.model",
        "ro.build.fingerprint",
    )
    aliases = {
        "ro.product.device": (
            "ro.product.system.device", "ro.product.product.device",
            "ro.product.vendor.device", "ro.product.odm.device",
            "ro.product.system_ext.device",
        ),
        "ro.product.model": (
            "ro.product.system.model", "ro.product.product.model",
            "ro.product.vendor.model", "ro.product.odm.model",
            "ro.product.system_ext.model",
        ),
        "ro.build.fingerprint": (
            "ro.system.build.fingerprint", "ro.product.build.fingerprint",
            "ro.vendor.build.fingerprint", "ro.odm.build.fingerprint",
            "ro.system_ext.build.fingerprint",
        ),
    }
    values = {key: [] for key in global_keys + legacy_partition_keys}
    scoped_values = {alias: [] for group in aliases.values() for alias in group}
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
            key, value = line.split("=", 1)
            entry = {"file": str(p), "line": line_no, "value": value.strip()}
            if key in values:
                values[key].append(entry)
            if key in scoped_values:
                scoped_values[key].append(entry)

    conflicts = {
        key: entries for key, entries in {**values, **scoped_values}.items()
        if len({entry["value"] for entry in entries}) > 1
    }
    missing_global = [key for key in global_keys if not values[key]]
    namespaced_only = {
        key: {
            "legacy_value_present": bool(values[key]),
            "partition_scoped_sources": {
                alias: scoped_values[alias] for alias in alternatives if scoped_values[alias]
            },
        }
        for key, alternatives in aliases.items()
        if not values[key] and any(scoped_values[alias] for alias in alternatives)
    }
    vendor_scope_expected = ["ro.vndk.version"]
    details = {
        "property_sources": values,
        "partition_scoped_sources": scoped_values,
        "conflicts": conflicts,
        "missing_properties": missing_global,
        "missing_global_properties": missing_global,
        "namespaced_only_properties": namespaced_only,
        "vendor_scope_expected_not_present_in_system_image": vendor_scope_expected,
        "read_errors": parse_errors,
    }
    record(
        "6-property-consistency",
        "needs-review" if conflicts or missing_global or parse_errors else "audit",
        details,
    )
    if conflicts:
        report["warnings"].append("Core Android properties conflict across System build.prop files; review partition precedence.")
    if missing_global:
        report["warnings"].append("Required global System properties are absent: " + ", ".join(missing_global))
    if parse_errors:
        report["warnings"].append("Some build.prop files could not be read during consistency audit.")

def stage7():
    """Inventory init scripts, rc service declarations and service binaries."""
    rc_files = [str(p) for p in ROOT.rglob("*.rc") if p.is_file()]
    declarations = []
    for p in ROOT.rglob("*.rc"):
        try:
            for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
                if re.match(r"^\s*service\s+", line):
                    declarations.append({"file": str(p), "line": n, "declaration": line.strip()[:300]})
        except OSError:
            continue
    record("7-init-services", "needs-review" if rc_files or declarations else "not-applicable",
           {"rc_files": rc_files[:300], "service_declarations": declarations[:500], "rc_count": len(rc_files), "service_count": len(declarations)})
    if rc_files or declarations:
        report["warnings"].append("Init/service configuration inventoried; service changes require matching init context, SELinux and dependency validation.")

def _absolute_android_symlink_status(target):
    """Resolve Android absolute paths against the extracted partition, not the host root."""
    parts = pathlib.PurePosixPath(target).parts[1:]
    if not parts:
        return "unresolved_absolute"
    first = parts[0]
    external = {
        "vendor", "odm", "vendor_dlkm", "odm_dlkm", "system_dlkm",
        "apex", "data", "storage", "mnt", "dev", "proc", "sys",
        "metadata", "linkerconfig",
    }
    if first == "system" and len(parts) > 1 and parts[1] in {
        "vendor", "odm", "vendor_dlkm", "odm_dlkm", "system_dlkm",
    }:
        return "external_mount"
    if first in external:
        return "external_mount"
    roots = {
        "system": ROOT / "system",
        "system_ext": ROOT / "system" / "system_ext",
        "product": ROOT / "system" / "product",
    }
    if first not in roots:
        return "unresolved_absolute"
    candidate = roots[first].joinpath(*parts[1:])
    if candidate.is_symlink():
        nested = os.readlink(candidate)
        if nested.startswith("/"):
            return _absolute_android_symlink_status(nested)
    return "resolved_internal" if candidate.exists() else "dangling_internal"


def _symlink_target_status(link, target):
    if target.startswith("/"):
        return _absolute_android_symlink_status(target)
    candidate = link.parent / target
    if candidate.is_symlink():
        nested = os.readlink(candidate)
        if nested.startswith("/"):
            return _absolute_android_symlink_status(nested)
    try:
        candidate.resolve(strict=False).relative_to(ROOT)
    except (OSError, ValueError):
        return "outside_tree"
    return "resolved_relative" if candidate.exists() else "dangling_relative"


def stage8():
    """Audit links using Android mount semantics, not the CI runner's filesystem root."""
    dangling, external, unresolved, outside, writable, setid, symlinks = [], [], [], [], [], [], []
    for p in ROOT.rglob("*"):
        try:
            if p.is_symlink():
                symlinks.append(str(p))
                target = os.readlink(p)
                state = _symlink_target_status(p, target)
                entry = {"path": str(p), "target": target, "classification": state}
                if state.startswith("dangling_"):
                    dangling.append(entry)
                elif state == "external_mount":
                    external.append(entry)
                elif state in ("unresolved_absolute", "outside_tree"):
                    unresolved.append(entry)
            elif p.is_dir():
                mode = p.stat().st_mode
                if mode & 0o002:
                    writable.append({"path": str(p), "mode": oct(mode & 0o777)})
            elif p.is_file():
                mode = p.stat().st_mode
                if mode & (0o4000 | 0o2000):
                    setid.append({"path": str(p), "mode": oct(mode & 0o7777)})
        except OSError:
            continue
    status = "needs-review" if dangling or unresolved or writable or setid else "audit"
    details = {
        "symlink_count": len(symlinks),
        "dangling_symlinks": dangling[:300],
        "external_mount_symlinks": external[:300],
        "unresolved_absolute_symlinks": unresolved[:300],
        "world_writable_dirs": writable[:300],
        "setid_files": setid[:300],
    }
    record("8-filesystem-metadata", status, details)
    if dangling or unresolved or writable or setid:
        report["warnings"].append("True internal dangling links, unresolved Android paths or unsafe permissions detected; external mount-point symlinks are not treated as missing files.")

def stage9():
    """Inventory overlays and app package files."""
    overlays = [str(p) for p in ROOT.rglob("*") if p.is_file() and ("overlay" in str(p.parent).lower() or p.name.endswith(".overlay.apk"))]
    apk = [str(p) for p in ROOT.rglob("*.apk") if p.is_file()]
    record("9-overlay-packages", "needs-review" if overlays or apk else "not-applicable", {"overlay_candidates": overlays[:500], "overlay_count": len(overlays), "apk_files": apk[:500], "apk_count": len(apk)})
    if overlays or apk:
        report["warnings"].append("Overlay/APK inventory only; package manifests, signatures, target SDK and overlay mappings require validation before replacement.")

def stage10():
    """Inventory VINTF manifests and fragments; do not merge or rewrite declarations."""
    vintf = [p for p in ROOT.rglob("*") if p.is_file() and (p.name.lower().startswith("manifest") or p.name.lower().startswith("compatibility_matrix")) and p.suffix.lower() in (".xml",)]
    parsed, errors = [], []
    for p in vintf[:500]:
        try:
            s = p.read_text(errors="replace")
            tags = sorted(set(re.findall(r"<\s*([A-Za-z0-9_:-]+)", s)))
            parsed.append({"file": str(p), "tags": tags[:100], "bytes": p.stat().st_size})
        except OSError as exc:
            errors.append({"file": str(p), "error": str(exc)})
    record("10-vintf-inventory", "needs-review" if parsed or errors else "not-applicable", {"xml_inventory": parsed, "file_count": len(vintf), "read_errors": errors})
    if parsed or errors:
        report["warnings"].append("VINTF manifest/matrix files inventoried only; declarations require vendor/device compatibility evidence.")

def stage11():
    """Audit priv-app/app package layout and permission XML references."""
    app_dirs, priv_dirs, perm_xml, names = [], [], [], []
    for p in ROOT.rglob("*"):
        try:
            if p.is_dir() and p.name in ("app", "priv-app"):
                (priv_dirs if p.name == "priv-app" else app_dirs).append(str(p))
            elif p.is_file() and p.suffix.lower() == ".xml" and ("permission" in p.name.lower() or "privapp" in p.name.lower()):
                perm_xml.append(str(p))
                content = p.read_text(errors="replace")
                names.extend({"file":str(p),"permission":m.group(1)} for m in re.finditer(r'<permission\s+name="([^"]+)"',content))
        except OSError:
            continue
    record("11-package-permissions", "needs-review" if priv_dirs or perm_xml else "not-applicable",
           {"app_dirs":app_dirs[:200],"priv_app_dirs":priv_dirs[:200],"permission_xml":perm_xml[:300],"permission_names":names[:500]})
    if priv_dirs or perm_xml:
        report["warnings"].append("Privileged package/permission XML inventory only; permission grants and package placement are not altered.")

def stage12():
    """Inventory firmware and module artifacts found inside system."""
    candidates=[]
    for p in ROOT.rglob("*"):
        if p.is_file() and (p.suffix.lower() in (".ko",".bin",".fw") or "firmware" in p.parts or "modules" in p.parts):
            candidates.append(str(p))
    record("12-firmware-modules", "needs-review" if candidates else "not-applicable", {"candidates":candidates[:500],"count":len(candidates)})
    if candidates:
        report["warnings"].append("Firmware/module paths detected; hardware compatibility must be confirmed against A31 vendor/kernel.")

def stage13():
    """Inventory boot animation and font/UI assets."""
    candidates=[]
    for p in ROOT.rglob("*"):
        if p.is_file() and (p.name.lower().startswith("bootanimation") or p.suffix.lower() in (".ttf",".otf") or "font" in p.parts):
            candidates.append({"path":str(p),"bytes":p.stat().st_size})
    record("13-ui-assets", "needs-review" if candidates else "not-applicable", {"candidates":candidates[:500],"count":len(candidates)})
    if candidates:
        report["warnings"].append("UI assets inventoried only; assets are not replaced.")

def stage14():
    """Audit duplicate shared-library basenames."""
    groups={}
    for p in ROOT.rglob("*.so"):
        if p.is_file(): groups.setdefault(p.name,[]).append(str(p))
    duplicates={k:v for k,v in groups.items() if len(v)>1}
    record("14-library-duplicates", "needs-review" if duplicates else "audit", {"duplicate_basenames":duplicates})
    if duplicates:
        report["warnings"].append("Duplicate library basenames found; basename duplication alone does not imply conflict.")

def stage15():
    """Count common config-file types by top-level partition."""
    counts={}
    for p in ROOT.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".xml",".rc",".prop",".conf",".cfg"):
            part=p.parts[len(ROOT.parts)] if len(p.parts)>len(ROOT.parts) else "root"
            bucket=counts.setdefault(part,{})
            bucket[p.suffix.lower()]=bucket.get(p.suffix.lower(),0)+1
    record("15-config-surface", "audit", {"partition_extension_counts":counts})


def stage16():
    """Audit partition layout only when the input is a multi-partition tree.

    A system.img extraction is already rooted at /system. Treating absent
    sibling partitions as missing would create false alarms because vendor,
    product, odm and system_ext are not payloads of a system-only image.
    """
    # Partition expectations come from the selected device profile, not from
    # assumptions about the donor GSI's logical-partition layout.
    expected=tuple(TARGET_PROFILE.get("logical_partitions",("system","vendor","product","odm")))
    system_ext_layout=TARGET_PROFILE.get("system_ext_layout","unknown")
    if (ROOT/"system").is_dir():
        details={}
        for name in expected:
            p=ROOT/name
            details[name]={"present":p.exists(),"build_prop":(str(p/"build.prop") if (p/"build.prop").is_file() else None),"bytes":sum(x.stat().st_size for x in p.rglob("*") if x.is_file()) if p.exists() else 0}
        absent=[k for k,v in details.items() if not v["present"]]
        separate_system_ext=(ROOT/"system_ext").exists()
        merged_system_ext=(ROOT/"system"/"system_ext").exists()
        unexpected_system_ext=separate_system_ext and system_ext_layout=="merged_under_system"
        record("16-partition-layout","needs-review" if absent or unexpected_system_ext or system_ext_layout=="unknown" else "audit",
               {"scope":"multi-partition-tree","partitions":details,"missing":absent,
                "system_ext":{"target_layout":system_ext_layout,"merged_path_present":merged_system_ext,
                              "separate_partition_present":separate_system_ext,
                              "note":"A separate system_ext sibling is reviewed when the selected target profile declares system_ext merged beneath system."}})
    elif (ROOT/"build.prop").is_file():
        record("16-partition-layout","not-assessable",
               {"scope":"system-image-root",
                "system_build_prop":str(ROOT/"build.prop"),
                "reason":"A system-only image does not contain sibling logical partitions; their presence cannot be inferred from this input."})
    else:
        record("16-partition-layout","needs-review",
               {"scope":"unknown","reason":"Input root is neither a recognizable system-image root nor a multi-partition tree."})

def stage17():
    """Inventory SELinux file-context rule files."""
    candidates=[str(p) for p in ROOT.rglob("*") if p.is_file() and ("file_context" in p.name.lower() or p.name.endswith(".fc"))]
    lines=[]
    for p in ROOT.rglob("*"):
        if p.is_file() and ("file_context" in p.name.lower() or p.name.endswith(".fc")):
            try: lines.append({"file":str(p),"rule_lines":sum(1 for line in p.read_text(errors="replace").splitlines() if line.strip() and not line.lstrip().startswith("#"))})
            except OSError: pass
    record("17-selinux-file-contexts","needs-review" if candidates else "not-applicable",{"files":candidates[:300],"rule_counts":lines,"count":len(candidates)})

def stage18():
    """Inventory linker configuration/namespace files."""
    candidates=[str(p) for p in ROOT.rglob("*") if p.is_file() and (p.name.startswith("ld.config") or p.name == "linker.config")]
    record("18-linker-config","needs-review" if candidates else "not-applicable",{"files":candidates[:300],"count":len(candidates)})

def stage19():
    """Inventory init property triggers and import directives."""
    rc=[]
    for p in ROOT.rglob("*.rc"):
        try:
            for n,line in enumerate(p.read_text(errors="replace").splitlines(),1):
                s=line.strip()
                if s.startswith("on ") or s.startswith("import "):
                    rc.append({"file":str(p),"line":n,"directive":s[:300]})
        except OSError: pass
    record("19-init-triggers-imports","needs-review" if rc else "not-applicable",{"directives":rc[:500],"count":len(rc)})

def stage20():
    """Validate standard XML documents; separate Samsung multi-root data and empty placeholders."""
    files = [p for p in ROOT.rglob("*.xml") if p.is_file()]
    valid, bad, fragments, empty = [], [], [], []
    import xml.etree.ElementTree as ET
    for p in files[:2000]:
        try:
            if p.stat().st_size == 0:
                empty.append(str(p))
                continue
            ET.parse(p)
            valid.append(str(p))
        except ET.ParseError as exc:
            entry = {"file": str(p), "error": str(exc)[:300]}
            samsung_data_family = (
                p.name == "ADP.xml"
                or p.name.startswith("ASKS")
                or p.name.startswith("RPAB")
                or p.name == "protection_list.xml"
            )
            if "junk after document element" in str(exc) and samsung_data_family:
                fragments.append(entry)
            else:
                bad.append(entry)
        except OSError as exc:
            bad.append({"file": str(p), "error": str(exc)[:300]})
    details = {
        "checked": len(valid) + len(bad) + len(fragments) + len(empty),
        "total_xml_files": len(files),
        "skipped_count": max(0, len(files) - 2000),
        "valid_count": len(valid),
        "invalid": bad[:300],
        "invalid_count": len(bad),
        "multi_root_or_fragment_candidates": fragments[:300],
        "multi_root_or_fragment_count": len(fragments),
        "empty_placeholders": empty[:300],
        "empty_placeholder_count": len(empty),
    }
    record("20-xml-wellformedness", "needs-review" if bad else ("audit" if files else "not-applicable"), details)


def main():
    for fn in (stage1, stage2, stage3, stage4, stage5, stage6, stage7, stage8, stage9, stage10, stage11, stage12, stage13, stage14, stage15, stage16, stage17, stage18, stage19, stage20):
        fn()
    REPORT.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()

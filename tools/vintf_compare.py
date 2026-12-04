#!/usr/bin/env python3
"""Compare VINTF XML inventories; report incomplete parsing instead of hiding it."""
import argparse
import json
import pathlib
import re
import xml.etree.ElementTree as ET


def _text_or_attr(element, child_name, attr_name=None):
    value = element.findtext(child_name)
    if value and value.strip():
        return value.strip()
    value = element.attrib.get(attr_name or child_name)
    return value.strip() if value and value.strip() else None


def _fqname_parts(value):
    match = re.fullmatch(r"(?:@([^:]+)::)?([^/]+)/(.+)", value.strip())
    if not match:
        return None
    return match.group(2), match.group(3), match.group(1)


def inventory(root, parse_errors=None, root_metadata=None):
    root = pathlib.Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"VINTF tree does not exist or is not a directory: {root}")
    errors = parse_errors if parse_errors is not None else []
    items = []
    for path in sorted(root.rglob("*.xml")):
        relative_parts={part.lower() for part in path.relative_to(root).parts[:-1]}
        if root.name.lower() != "vintf" and "vintf" not in relative_parts:
            continue
        try:
            doc = ET.parse(path).getroot()
        except (OSError, ET.ParseError) as exc:
            errors.append({
                "file": str(path.relative_to(root)),
                "error_type": type(exc).__name__,
                "error": str(exc),
            })
            continue
        root_tag = doc.tag.split("}")[-1]
        if root_metadata is not None and root_tag in ("manifest", "compatibility-matrix"):
            root_metadata.append({
                "file": str(path.relative_to(root)),
                "root": root_tag,
                "type": doc.attrib.get("type"),
                "target_level": doc.attrib.get("target-level"),
                "level": doc.attrib.get("level"),
            })
        matrix_type = doc.attrib.get("type") if root_tag == "compatibility-matrix" else None
        if root_tag == "compatibility-matrix" and matrix_type not in ("framework", "device"):
            errors.append({"file": str(path.relative_to(root)), "error_type": "UnknownMatrixType", "error": f"unsupported compatibility-matrix type: {matrix_type!r}"})
        for hal in doc.iter():
            if hal.tag.split("}")[-1] != "hal":
                continue
            name = _text_or_attr(hal, "name")
            if not name:
                continue
            transport = _text_or_attr(hal, "transport")
            version = _text_or_attr(hal, "version")
            versions = [(x.text or "").strip() for x in hal if x.tag.split("}")[-1] == "version" and (x.text or "").strip()]
            if not versions and version:
                versions = [version]
            fmt = hal.attrib.get("format")
            optional_raw = hal.attrib.get("optional", "false").lower()
            if optional_raw not in ("true", "false"):
                errors.append({"file": str(path.relative_to(root)), "error_type": "InvalidOptional", "error": f"invalid optional value {optional_raw!r}"})
            optional = optional_raw == "true"
            found_interface = False
            for interface in hal.findall(".//interface"):
                iname = _text_or_attr(interface, "name")
                if not iname:
                    continue
                found_interface = True
                instances = [
                    ((x.text or "").strip(), "exact")
                    for x in interface if x.tag.split("}")[-1] == "instance"
                    if (x.text or "").strip()
                ]
                instances.extend(
                    ((x.text or "").strip(), "regex")
                    for x in interface if x.tag.split("}")[-1] == "regex-instance"
                    if (x.text or "").strip()
                )
                fqnames = [
                    (x.text or "").strip()
                    for x in interface.findall("fqname")
                    if (x.text or "").strip()
                ]
                for inst, instance_type in instances:
                    items.append({
                        "package": name, "interface": iname, "instance": inst,
                        "instance_type": instance_type, "transport": transport,
                        "version": version, "versions": versions, "format": fmt,
                        "optional": optional, "matrix_type": matrix_type,
                        "matrix_level": doc.attrib.get("level") if root_tag == "compatibility-matrix" else None,
                        "manifest_target_level": doc.attrib.get("target-level") if root_tag == "manifest" else None,
                        "manifest_type": doc.attrib.get("type") if root_tag == "manifest" else None,
                        "file": str(path.relative_to(root)), "root": root_tag,
                    })
                for fqname in fqnames:
                    parts = _fqname_parts(fqname)
                    if parts:
                        fi, inst, fq_version = parts
                        items.append({
                            "package": name, "interface": fi, "instance": inst,
                            "instance_type": "exact", "transport": transport,
                            "version": fq_version or version, "versions": [fq_version or version] if (fq_version or version) else versions,
                            "format": fmt, "optional": optional, "matrix_type": matrix_type,
                            "matrix_level": doc.attrib.get("level") if root_tag == "compatibility-matrix" else None,
                            "manifest_target_level": doc.attrib.get("target-level") if root_tag == "manifest" else None,
                            "manifest_type": doc.attrib.get("type") if root_tag == "manifest" else None,
                            "file": str(path.relative_to(root)), "root": root_tag,
                        })
                    else:
                        items.append({
                            "package": name, "interface": iname, "instance": fqname,
                            "instance_type": "exact", "transport": transport,
                            "version": version, "versions": versions, "format": fmt,
                            "optional": optional, "matrix_type": matrix_type,
                            "matrix_level": doc.attrib.get("level") if root_tag == "compatibility-matrix" else None,
                            "manifest_target_level": doc.attrib.get("target-level") if root_tag == "manifest" else None,
                            "manifest_type": doc.attrib.get("type") if root_tag == "manifest" else None,
                            "file": str(path.relative_to(root)), "root": root_tag,
                        })
            # Legacy HIDL manifests may place fqname directly under <hal>.
            if not found_interface:
                for node in hal.findall("fqname"):
                    fqname = (node.text or "").strip()
                    parts = _fqname_parts(fqname)
                    if not parts:
                        errors.append({
                            "file": str(path.relative_to(root)),
                            "error_type": "UnparsedFQName",
                            "error": f"Could not parse HAL fqname: {fqname}",
                        })
                        continue
                    iname, inst, fq_version = parts
                    items.append({
                        "package": name, "interface": iname, "instance": inst,
                        "instance_type": "exact", "transport": transport,
                        "version": fq_version or version, "versions": [fq_version or version] if (fq_version or version) else versions,
                        "format": fmt, "optional": optional, "matrix_type": matrix_type,
                        "matrix_level": doc.attrib.get("level") if root_tag == "compatibility-matrix" else None,
                        "manifest_target_level": doc.attrib.get("target-level") if root_tag == "manifest" else None,
                        "manifest_type": doc.attrib.get("type") if root_tag == "manifest" else None,
                        "file": str(path.relative_to(root)), "root": root_tag,
                    })
    return items


def _version_min(value, fmt):
    raw = str(value or "").strip().split("-", 1)[0].strip()
    if not raw:
        return None
    if fmt == "aidl":
        return int(raw) if re.fullmatch(r"\d+", raw) else None
    match = re.fullmatch(r"(\d+)\.(\d+)", raw)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _version_max(value, fmt):
    raw = str(value or "").strip()
    if not raw:
        return None
    if fmt == "aidl":
        match = re.fullmatch(r"(\d+)(?:-(\d+|∞))?", raw)
        if not match:
            return None
        return float("inf") if match.group(2) == "∞" else int(match.group(2) or match.group(1))
    match = re.fullmatch(r"(\d+)\.(\d+)(?:-(?:(\d+)\.(\d+)|(\d+)|∞))?", raw)
    if not match:
        return None
    major, minor, upper_major, upper_minor, upper_minor_only = match.groups()
    if "∞" in raw:
        return (int(major), float("inf"))
    if upper_major is not None:
        return (int(upper_major), int(upper_minor))
    if upper_minor_only is not None:
        return (int(major), int(upper_minor_only))
    return (int(major), int(minor))


def _version_requirement_matches(requirement, provided, fmt):
    # Matrix upper versions are informational; the provider must support the
    # matrix minimum. A newer provider version is not rejected for exceeding
    # the matrix's upper informational bound.
    if not requirement and fmt == "aidl":
        requirement = "1"
    if not provided and fmt == "aidl":
        provided = "1"
    required_min = _version_min(requirement, fmt)
    provided_max = _version_max(provided, fmt)
    if required_min is None or provided_max is None:
        return False, "unverified"
    if fmt == "aidl":
        return provided_max >= required_min, None
    if provided_max[0] != required_min[0]:
        return False, None
    return provided_max[1] >= required_min[1], None


def _instance_match(requirement, provided):
    pattern = requirement.get("instance", "")
    if requirement.get("instance_type") == "regex":
        try:
            return re.fullmatch(pattern, provided or "") is not None, None
        except re.error as exc:
            return False, str(exc)
    return (pattern in ("", ".*") or pattern == provided), None


def _assess_matrix_requirements(requirements, provider_manifest, system_sdk):
    satisfied, missing_required, missing_optional = [], [], []
    incompatible_versions, incompatible_transports, unverified = [], [], []
    optional_supported = system_sdk is not None and system_sdk < 36
    for requirement in requirements:
        req_format = (requirement.get("format") or "hidl").lower()
        optional_effective = bool(requirement.get("optional")) and optional_supported
        candidates = [
            item for item in provider_manifest
            if item.get("package") == requirement.get("package")
            and item.get("interface") == requirement.get("interface")
            and (item.get("format") or "hidl").lower() == req_format
        ]
        instance_matches = []
        regex_errors = []
        for item in candidates:
            matched, error = _instance_match(requirement, item.get("instance"))
            if error:
                regex_errors.append(error)
            elif matched:
                instance_matches.append(item)
        if regex_errors:
            unverified.append({"requirement": requirement, "reason": "invalid regex-instance", "errors": regex_errors})
            continue
        if not instance_matches:
            target = missing_optional if optional_effective else missing_required
            target.append(requirement)
            continue
        versions = requirement.get("versions") or ([requirement.get("version")] if requirement.get("version") else [])
        if not versions and req_format == "aidl":
            versions = ["1"]
        version_results = []
        for item in instance_matches:
            provided = item.get("version")
            checks = [_version_requirement_matches(req, provided, req_format) for req in versions]
            if not versions:
                checks = [(True, None)]
            if any(ok for ok, _ in checks):
                version_results.append((True, None, item))
            elif any(reason == "unverified" for _, reason in checks):
                version_results.append((False, "unverified", item))
        if not any(ok for ok, _, _ in version_results):
            if any(reason == "unverified" for _, reason, _ in version_results):
                unverified.append({"requirement": requirement, "reason": "manifest or matrix version syntax could not be classified"})
            elif optional_effective:
                missing_optional.append({**requirement, "reason": "optional HAL version not provided"})
            else:
                incompatible_versions.append({"requirement": requirement, "provided": [x.get("version") for x in instance_matches]})
            continue
        transport = requirement.get("transport")
        if transport:
            compatible_transport = [x for ok, _, x in version_results if ok and (not x.get("transport") or x.get("transport") == transport)]
            if not compatible_transport:
                incompatible_transports.append({"requirement": requirement, "provided": [x.get("transport") for x in instance_matches]})
                continue
        satisfied.append({"requirement": requirement, "provided": next(x for ok, _, x in version_results if ok)})
    return {
        "satisfied": satisfied, "missing_required": missing_required,
        "missing_optional": missing_optional, "incompatible_versions": incompatible_versions,
        "incompatible_transports": incompatible_transports, "unverified": unverified,
    }


def _read_system_sdk(root):
    candidates = [
        root / "system" / "build.prop",
        root / "build.prop",
        root / "system" / "etc" / "prop.default",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip().startswith("ro.build.version.sdk="):
                    return int(line.split("=", 1)[1].strip())
        except (OSError, ValueError):
            continue
    return None


def matrix_compatibility(target_entries, donor_entries, parse_errors, target_root_metadata=None, donor_root_metadata=None, system_sdk=None):
    all_target_framework = [x for x in target_entries if x.get("root") == "compatibility-matrix" and x.get("matrix_type") == "framework"]
    donor_device = [x for x in donor_entries if x.get("root") == "compatibility-matrix" and x.get("matrix_type") == "device"]
    target_manifest = [x for x in target_entries if x.get("root") == "manifest"]
    donor_manifest = [x for x in donor_entries if x.get("root") == "manifest"]
    donor_root_metadata = donor_root_metadata or []
    target_root_metadata = target_root_metadata or []
    target_levels = sorted({str(x.get("target_level")) for x in donor_root_metadata if x.get("root") == "manifest" and x.get("target_level") not in (None, "")})
    available_levels = sorted({str(x.get("level")) for x in target_root_metadata if x.get("root") == "compatibility-matrix" and x.get("type") == "framework" and x.get("level") not in (None, "")})
    target_level = target_levels[0] if len(target_levels) == 1 else None
    if target_level is not None:
        target_framework = [x for x in all_target_framework if x.get("matrix_level") in (None, "", target_level)]
    else:
        target_framework = []
    framework = _assess_matrix_requirements(target_framework, donor_manifest, system_sdk)
    device = _assess_matrix_requirements(donor_device, target_manifest, system_sdk)
    all_unverified = framework["unverified"] + device["unverified"]
    all_missing = framework["missing_required"] + device["missing_required"]
    all_version_errors = framework["incompatible_versions"] + device["incompatible_versions"]
    all_transport_errors = framework["incompatible_transports"] + device["incompatible_transports"]
    if parse_errors["target"] or parse_errors["donor"]:
        status = "INCOMPLETE"
    elif all_missing or all_version_errors or all_transport_errors:
        status = "FAIL"
    elif all_unverified:
        status = "UNVERIFIED"
    elif target_level is None:
        status = "UNVERIFIED_TARGET_LEVEL_MISSING_OR_AMBIGUOUS"
    elif not target_framework:
        status = "UNVERIFIED_NO_MATRIX_FOR_TARGET_LEVEL"
    else:
        status = "PASS_WITH_PARTIAL_COVERAGE"
    optional_semantics = (
        "optional_attribute_ignored_android_16_plus" if system_sdk is not None and system_sdk >= 36
        else "optional_attribute_honored_android_15_or_lower" if system_sdk is not None
        else "system_sdk_unknown_optional_treated_as_required"
    )
    return {
        "status": status,
        "system_sdk": system_sdk,
        "optional_semantics": optional_semantics,
        "target_vendor_fcm_level": target_level,
        "vendor_manifest_target_levels": target_levels,
        "available_framework_matrix_levels": available_levels,
        "framework_matrix_files": sorted({x["file"] for x in target_framework}),
        "device_matrix_files": sorted({x["file"] for x in donor_device}),
        "framework_requirement_count": len(target_framework),
        "device_requirement_count": len(donor_device),
        "framework": framework,
        "device": device,
        "unassessed_sections": ["kernel", "sepolicy", "vendor-ndk", "system-sdk", "avb"],
        "assessment": "HAL-only static matrix-to-manifest matching. It is not a full libvintf/checkvintf result and does not verify runtime service registration.",
    }



def compare(target, donor):
    target = pathlib.Path(target)
    donor = pathlib.Path(donor)
    parse_errors = {"target": [], "donor": []}
    target_root_metadata = []
    donor_root_metadata = []
    t = inventory(target, parse_errors["target"], target_root_metadata)
    d = inventory(donor, parse_errors["donor"], donor_root_metadata)
    keys = lambda x: (x["package"], x["interface"], x["instance"])
    tmap = {keys(x): x for x in t}
    dmap = {keys(x): x for x in d}
    missing = [dmap[k] for k in sorted(dmap.keys() - tmap.keys())]
    target_only = [tmap[k] for k in sorted(tmap.keys() - dmap.keys())]
    shared = [
        {
            "target": tmap[k],
            "donor": dmap[k],
            "metadata_difference": {
                field: {"target": tmap[k].get(field), "donor": dmap[k].get(field)}
                for field in ("transport", "version", "format")
                if tmap[k].get(field) != dmap[k].get(field)
            },
        }
        for k in sorted(dmap.keys() & tmap.keys())
    ]
    complete = not parse_errors["target"] and not parse_errors["donor"]
    system_sdk = _read_system_sdk(target)
    return {
        "schema": "a31-vintf-static-comparison-v2",
        "target_entries": t,
        "donor_entries": d,
        "donor_only_entries": missing,
        "target_only_entries": target_only,
        "shared_entries": shared,
        "matrix_compatibility": matrix_compatibility(t, d, parse_errors, target_root_metadata, donor_root_metadata, system_sdk),
        "system_sdk": system_sdk,
        "target_root_metadata": target_root_metadata,
        "donor_root_metadata": donor_root_metadata,
        "parse_errors": parse_errors,
        "comparison_complete": complete,
        "assessment": (
            "static XML inventory comparison only"
            if complete else "INCOMPLETE: one or more VINTF XML files could not be parsed"
        ),
        "limitations": [
            "Matrix requirement matching is a static approximation and does not replace libvintf/checkvintf or runtime service registration.",
            "Donor-only and target-only raw inventory entries are not compatibility verdicts; inspect matrix_compatibility and optionality.",
            "Regex-instance uses Python regular expressions; unsupported version syntax is reported UNVERIFIED rather than guessed.",
            "Any XML parse error makes the inventory incomplete; do not treat omitted entries as absent HALs.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target_tree")
    parser.add_argument("donor_tree")
    parser.add_argument("--output", default="vintf-static-comparison.json")
    args = parser.parse_args()
    try:
        report = compare(args.target_tree, args.donor_tree)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    pathlib.Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
    print("Donor-only VINTF entries:", len(report["donor_only_entries"]))
    print("VINTF parse errors:",
          len(report["parse_errors"]["target"]) + len(report["parse_errors"]["donor"]))
    matrix = report["matrix_compatibility"]
    print("VINTF matrix compatibility:", matrix["status"])
    print("Required matrix HAL gaps:",
          len(matrix["framework"]["missing_required"]) + len(matrix["device"]["missing_required"]))
    if not report["comparison_complete"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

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


def inventory(root, parse_errors=None):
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
        for hal in doc.iter():
            if not hal.tag.endswith("hal"):
                continue
            name = _text_or_attr(hal, "name")
            if not name:
                continue
            transport = _text_or_attr(hal, "transport")
            version = _text_or_attr(hal, "version")
            fmt = hal.attrib.get("format")
            found_interface = False
            for interface in hal.findall(".//interface"):
                iname = _text_or_attr(interface, "name")
                if not iname:
                    continue
                found_interface = True
                instances = [
                    (x.text or "").strip()
                    for x in interface.findall("instance")
                    if (x.text or "").strip()
                ]
                instances.extend(
                    (x.text or "").strip()
                    for x in interface.findall("regex-instance")
                    if (x.text or "").strip()
                )
                fqnames = [
                    (x.text or "").strip()
                    for x in interface.findall("fqname")
                    if (x.text or "").strip()
                ]
                for inst in instances:
                    items.append({
                        "package": name, "interface": iname, "instance": inst,
                        "transport": transport, "version": version, "format": fmt,
                        "file": str(path.relative_to(root)),
                        "root": doc.tag.split("}")[-1],
                    })
                for fqname in fqnames:
                    parts = _fqname_parts(fqname)
                    if parts:
                        fi, inst, fq_version = parts
                        items.append({
                            "package": name, "interface": fi, "instance": inst,
                            "transport": transport,
                            "version": fq_version or version, "format": fmt,
                            "file": str(path.relative_to(root)),
                            "root": doc.tag.split("}")[-1],
                        })
                    else:
                        items.append({
                            "package": name, "interface": iname, "instance": fqname,
                            "transport": transport, "version": version, "format": fmt,
                            "file": str(path.relative_to(root)),
                            "root": doc.tag.split("}")[-1],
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
                        "transport": transport, "version": fq_version or version,
                        "format": fmt, "file": str(path.relative_to(root)),
                        "root": doc.tag.split("}")[-1],
                    })
    return items


def compare(target, donor):
    parse_errors = {"target": [], "donor": []}
    t = inventory(target, parse_errors["target"])
    d = inventory(donor, parse_errors["donor"])
    keys = lambda x: (x["package"], x["interface"], x["instance"])
    tmap = {keys(x): x for x in t}
    dmap = {keys(x): x for x in d}
    missing = [dmap[k] for k in sorted(dmap.keys() - tmap.keys())]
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
    return {
        "schema": "a31-vintf-static-comparison-v2",
        "target_entries": t,
        "donor_entries": d,
        "donor_only_entries": missing,
        "shared_entries": shared,
        "parse_errors": parse_errors,
        "comparison_complete": complete,
        "assessment": (
            "static XML inventory comparison only"
            if complete else "INCOMPLETE: one or more VINTF XML files could not be parsed"
        ),
        "limitations": [
            "Does not interpret full VINTF compatibility-matrix semantics, framework/device compatibility, SELinux, runtime service registration, or HAL implementation.",
            "A donor-only entry is not proof the target must provide it; a shared entry is not proof compatibility. Review manifest and matrix context.",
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
    if not report["comparison_complete"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

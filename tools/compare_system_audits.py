#!/usr/bin/env python3
"""Compare target and donor system-tree audit inventories; never infer runtime compatibility."""
import argparse
import json
import pathlib


def load(path):
    data = json.loads(pathlib.Path(path).read_text())
    if not isinstance(data, dict) or not isinstance(data.get("elf"), list):
        raise ValueError("Report lacks ELF inventory")
    for item in data["elf"]:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ValueError("Malformed ELF inventory entry")
        if item.get("needed") is not None and not isinstance(item["needed"], list):
            raise ValueError("Malformed DT_NEEDED field")
    return data


def index_by_soname(data):
    result = {}
    for item in data["elf"]:
        result.setdefault(item.get("soname") or pathlib.Path(item["path"]).name, []).append(item)
    return result


def compare(target, donor):
    target_index = index_by_soname(target)
    donor_index = index_by_soname(donor)
    required = {name for item in target["elf"] for name in item.get("needed", [])}
    shared = []
    for name in sorted(set(target_index) & set(donor_index)):
        target_items = target_index[name]
        donor_items = donor_index[name]
        abi_differences = []
        for left in target_items:
            for right in donor_items:
                if (left.get("machine"), left.get("elf_class"), left.get("endianness")) != (
                    right.get("machine"), right.get("elf_class"), right.get("endianness")
                ):
                    abi_differences.append({
                        "target": left["path"], "target_machine": left.get("machine"),
                        "target_class": left.get("elf_class"), "target_endianness": left.get("endianness"),
                        "donor": right["path"], "donor_machine": right.get("machine"),
                        "donor_class": right.get("elf_class"), "donor_endianness": right.get("endianness"),
                    })
        shared.append({
            "soname": name,
            "target_paths": sorted(x["path"] for x in target_items),
            "donor_paths": sorted(x["path"] for x in donor_items),
            "abi_differences": abi_differences,
        })
    return {
        "schema": "a31-elf-report-comparison-v2",
        "target_root": target.get("root"),
        "donor_root": donor.get("root"),
        "missing_soname_names_in_donor": sorted(set(target_index) - set(donor_index)),
        "target_needed_names_missing_from_target_inventory": sorted(required - set(target_index)),
        "target_needed_names_missing_from_donor_inventory": sorted(required - set(donor_index)),
        "shared_soname_abi_evidence": shared,
        "interpretation": [
            "Inventory only: not proof of loadability or incompatibility.",
            "Android linker namespaces, partition visibility, symbol versions and runtime service wiring are not evaluated.",
            "Duplicate paths or matching SONAMEs are not deletion instructions.",
        ],
        "runtime_compatibility": "NOT ASSESSED",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("donor")
    parser.add_argument("--output", default="elf-compare.json")
    args = parser.parse_args()
    result = compare(load(args.target), load(args.donor))
    pathlib.Path(args.output).write_text(json.dumps(result, indent=2) + "\\n")
    print("Wrote", args.output)


if __name__ == "__main__":
    main()

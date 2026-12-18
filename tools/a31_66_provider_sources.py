#!/usr/bin/env python3
"""Find candidate source bindings for the resolved A31 early-storage providers.

A literal match is evidence for review, not proof of registration, build or probe.
"""
import argparse
import json
import subprocess
from pathlib import Path

EXTRA = {
    "mediatek,mt6768-mmc",
    "mediatek,mt6768-pwrap",
    "mediatek,mt6358",
}
GENERIC = {"syscon", "simple-mfd", "simple-bus"}


def required_bindings(report):
    if not report["summary"]["pass"]:
        raise ValueError("resolved DT provider audit did not pass")
    values = set(EXTRA)
    for entries in report["dependencies"].values():
        for entry in entries:
            values.update(entry["compatible"])
    return sorted(values - GENERIC)


def candidates(tree, binding):
    result = subprocess.run(
        ["git", "-C", str(tree), "grep", "-l", "-F", "-e",
         '"' + binding + '"', "HEAD", "--", "drivers", "arch/arm64"],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError("git grep failed: " + result.stderr.strip())
    paths = []
    for line in result.stdout.splitlines():
        path = line.removeprefix("HEAD:")
        if not path.endswith(".c"):
            continue
        source = Path(path)
        makefile = tree / source.parent / "Makefile"
        kbuild = tree / source.parent / "Kbuild"
        rules = []
        for build_file in (makefile, kbuild):
            if build_file.is_file():
                for rule in build_file.read_text(errors="replace").splitlines():
                    if source.stem + ".o" in rule:
                        rules.append({"file": str(build_file.relative_to(tree)), "rule": rule.strip()})
        paths.append({"path": path, "direct_object_rules": rules})
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dependencies", required=True, type=Path)
    parser.add_argument("--kernel", required=True, type=Path)
    parser.add_argument("--modules", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    bindings = required_bindings(json.loads(args.dependencies.read_text()))
    records = []
    for binding in bindings:
        matches = {name: candidates(tree, binding) for name, tree in
                   (("kernel", args.kernel), ("modules", args.modules))}
        records.append({"compatible": binding, "candidates": matches,
                        "state": "source-candidate" if any(matches.values()) else "no-literal-driver-match"})
    report = {"schema": 1, "records": records,
              "unmatched": [r["compatible"] for r in records if r["state"] != "source-candidate"],
              "physical_probe_verified": False,
              "boundary": "Literal C source and direct object rule inventory only. Review indirect bindings, dependencies, registration and actual compiled configuration before changing DT or enabling drivers."}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"binding_count": len(records), "unmatched": report["unmatched"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

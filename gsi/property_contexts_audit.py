#!/usr/bin/env python3
"""Read-only Android property_contexts collision audit.

This deliberately does not rewrite policy. Android property-info matching has
version-specific parsing/precedence rules; findings marked overlap_candidate
must be confirmed with the target platform's libpropertyinfoserializer parser.
"""
import argparse
import collections
import json
import pathlib
import re


def parse_file(path, root):
    rows = []
    for number, raw in enumerate(path.read_text(errors="replace").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Remove trailing comments only when separated by whitespace.
        line = re.split(r"\s+#", line, maxsplit=1)[0].strip()
        cols = line.split()
        if len(cols) < 2:
            rows.append({"file": path.relative_to(root).as_posix(),
                         "line": number, "raw": raw, "parse_error": "fewer than 2 fields"})
            continue
        key = cols[0]
        if len(cols) > 2 and cols[1] in ("prefix", "exact"):
            mode = cols[1]
            context_index = 2
        else:
            # Legacy format: <property> <context> [optional type]
            mode = "exact"
            context_index = 1
        rows.append({
            "file": path.relative_to(root).as_posix(), "line": number,
            "key": key, "mode": mode, "context": cols[context_index],
            "extra": cols[context_index + 1:],
        })
    return rows


def audit(root):
    files = sorted(p for p in root.rglob("*") if p.is_file()
                   and "property_context" in p.name.lower())
    rules = []
    errors = []
    for path in files:
        try:
            rules.extend(parse_file(path, root))
        except OSError as exc:
            errors.append({"file": str(path), "error": str(exc)})

    exact = collections.defaultdict(list)
    prefixes = collections.defaultdict(list)
    for row in rules:
        if "key" not in row:
            continue
        (prefixes if row["mode"] == "prefix" else exact)[row["key"]].append(row)

    duplicate_exact = {k: v for k, v in exact.items() if len(v) > 1}
    conflicting_exact = {
        k: v for k, v in duplicate_exact.items()
        if len({x["context"] for x in v}) > 1
    }
    # Duplicate prefix rules are a distinct failure class. In particular,
    # init.svc.* prefix collisions can prevent property-area initialization.
    duplicate_prefix = {k: v for k, v in prefixes.items() if len(v) > 1}
    conflicting_prefix = {
        k: v for k, v in duplicate_prefix.items()
        if len({x["context"] for x in v}) > 1
    }

    overlaps = []
    for prefix, prefix_rows in prefixes.items():
        for key, exact_rows in exact.items():
            if key.startswith(prefix) and key != prefix:
                overlaps.append({
                    "prefix_rule": prefix_rows, "exact_rule_key": key,
                    "exact_rules": exact_rows,
                    "classification": "overlap_candidate_not_proven_conflict",
                })

    return {
        "schema": "a31-property-context-audit-v1",
        "root": str(root), "files": [p.relative_to(root).as_posix() for p in files],
        "rule_count": len([r for r in rules if "key" in r]),
        "parse_errors": [r for r in rules if "parse_error" in r] + errors,
        "duplicate_exact_keys": duplicate_exact,
        "conflicting_exact_contexts": conflicting_exact,
        "duplicate_prefix_keys": duplicate_prefix,
        "conflicting_prefix_contexts": conflicting_prefix,
        "explicit_prefix_exact_overlap_candidates": overlaps,
        "rules": rules,
        "safety": {
            "read_only": True, "files_modified": [],
            "warning": "Prefix/exact overlap is a candidate only. Confirm precedence and grammar with the target Android release parser before changing policy.",
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tree", help="Extracted system tree")
    parser.add_argument("--output", default="property-context-audit.json")
    args = parser.parse_args()
    root = pathlib.Path(args.tree).resolve()
    if not root.is_dir():
        raise SystemExit("tree must be an existing directory")
    report = audit(root)
    pathlib.Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
    print("Property-context audit:", args.output,
          "| rules:", report["rule_count"],
          "| conflicting exact keys:", len(report["conflicting_exact_contexts"]),
          "| duplicate prefix keys:", len(report["duplicate_prefix_keys"]),
          "| conflicting prefix contexts:", len(report["conflicting_prefix_contexts"]),
          "| prefix/exact overlap candidates:",
          len(report["explicit_prefix_exact_overlap_candidates"]),
          "| parse errors:", len(report["parse_errors"]))
    print("Read-only: no policy files changed.")


if __name__ == "__main__":
    main()

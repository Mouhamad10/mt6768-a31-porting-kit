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


def parse_file(path, root, source="primary"):
    rows = []
    for number, raw in enumerate(path.read_text(errors="replace").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Remove trailing comments only when separated by whitespace.
        line = re.split(r"\s+#", line, maxsplit=1)[0].strip()
        cols = line.split()
        if len(cols) < 2:
            rows.append({"source": source, "file": path.relative_to(root).as_posix(),
                         "line": number, "raw": raw, "parse_error": "fewer than 2 fields"})
            continue
        # AOSP property_contexts grammar:
        #   <property> <selinux_context> [exact] [type [enum values...]]
        # Prefix is the default when the optional "exact" token is absent.
        # Do not interpret the SELinux context as a match mode: doing so
        # silently misclassified every canonical AOSP entry as exact.
        key, context = cols[0], cols[1]
        tail = cols[2:]
        exact_positions = [i for i, token in enumerate(tail) if token == "exact"]
        prefix_positions = [i for i, token in enumerate(tail) if token == "prefix"]
        if exact_positions and prefix_positions:
            rows.append({"source": source, "file": path.relative_to(root).as_posix(),
                         "line": number, "raw": raw,
                         "parse_error": "both exact and prefix match modes specified"})
            continue
        if len(exact_positions) > 1 or len(prefix_positions) > 1:
            rows.append({"file": path.relative_to(root).as_posix(),
                         "line": number, "raw": raw,
                         "parse_error": "duplicate match mode token"})
            continue
        mode = "exact" if exact_positions else "prefix"
        mode_pos = exact_positions[0] if exact_positions else (
            prefix_positions[0] if prefix_positions else None
        )
        extra = tail[:mode_pos] + tail[mode_pos + 1:] if mode_pos is not None else tail
        rows.append({
            "source": source, "file": path.relative_to(root).as_posix(), "line": number,
            "key": key, "mode": mode, "context": context, "extra": extra,
        })
    return rows


def audit(root, compare_roots=None):
    # Optional comparison trees let the same audit detect collisions between
    # a GSI/system tree and a separately extracted target vendor/odm tree.
    # Roots remain read-only and every rule records its source label.
    roots = [("primary", pathlib.Path(root).resolve())]
    for index, other in enumerate(compare_roots or [], 1):
        other = pathlib.Path(other).resolve()
        if not other.is_dir():
            raise ValueError(f"comparison tree is not a directory: {other}")
        if any(other == existing for _, existing in roots):
            raise ValueError(f"comparison tree duplicates an existing root: {other}")
        roots.append((f"compare_{index}", other))

    files_by_source = {}
    rules = []
    errors = []
    for source, source_root in roots:
        files = sorted(p for p in source_root.rglob("*") if p.is_file()
                       and "property_context" in p.name.lower())
        files_by_source[source] = [p.relative_to(source_root).as_posix() for p in files]
        for path in files:
            try:
                rules.extend(parse_file(path, source_root, source=source))
            except OSError as exc:
                errors.append({"source": source, "file": str(path), "error": str(exc)})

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
        "root": str(roots[0][1]), "files": files_by_source["primary"], "source_files": files_by_source,
        "compared_roots": [{"source": label, "root": str(path)} for label, path in roots],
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
    parser.add_argument("--compare-tree", action="append", default=[],
                        help="Additional extracted tree to compare (repeatable; e.g. target vendor/odm)")
    args = parser.parse_args()
    root = pathlib.Path(args.tree).resolve()
    if not root.is_dir():
        raise SystemExit("tree must be an existing directory")
    compare_roots = [pathlib.Path(value).resolve() for value in args.compare_tree]
    for other in compare_roots:
        if not other.is_dir():
            raise SystemExit(f"comparison tree must be an existing directory: {other}")
    report = audit(root, compare_roots=compare_roots)
    pathlib.Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
    print("Property-context audit:", args.output,
          "| rules:", report["rule_count"],
          "| conflicting exact keys:", len(report["conflicting_exact_contexts"]),
          "| duplicate prefix keys:", len(report["duplicate_prefix_keys"]),
          "| conflicting prefix contexts:", len(report["conflicting_prefix_contexts"]),
          "| prefix/exact overlap candidates:",
          len(report["explicit_prefix_exact_overlap_candidates"]),
          "| parse errors:", len(report["parse_errors"]))
    if compare_roots:
        print("Compared trees:", ", ".join(str(p) for p in compare_roots))
    print("Read-only: no policy files changed.")


if __name__ == "__main__":
    main()

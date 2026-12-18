#!/usr/bin/env python3
"""Materialize the pinned source trees used by the A31 Linux 6.6 port."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


REVISION = re.compile(r"^[0-9a-f]{40}$")
SOURCE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def load_manifest(path: Path) -> list[dict[str, str]]:
    data = json.loads(path.read_text())
    if data.get("schema") != 1 or not isinstance(data.get("sources"), list):
        raise ValueError("unsupported source manifest")
    sources = data["sources"]
    names = set()
    for source in sources:
        required = {"name", "url", "branch", "revision", "role"}
        if set(source) != required:
            raise ValueError("source manifest fields are invalid")
        if not SOURCE_NAME.fullmatch(source["name"]) or source["name"] in names:
            raise ValueError("source manifest names must be unique")
        if not source["url"].startswith("https://") or not REVISION.fullmatch(source["revision"]):
            raise ValueError("source manifest URL or revision is invalid")
        names.add(source["name"])
    return sources


def run(command: list[str]) -> str:
    return subprocess.check_output(command, text=True, stderr=subprocess.STDOUT).strip()


def materialize(sources: list[dict[str, str]], destination: Path) -> list[dict[str, str]]:
    destination = destination.resolve()
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("destination must be absent or empty")
    destination.mkdir(parents=True, exist_ok=True)
    report = []
    for source in sources:
        tree = destination / source["name"]
        # Fetch the immutable revision, not the moving branch tip.
        run(["git", "init", str(tree)])
        run(["git", "-C", str(tree), "remote", "add", "origin", source["url"]])
        try:
            run(["git", "-C", str(tree), "fetch", "--no-tags", "--depth", "1", "origin", source["revision"]])
            run(["git", "-C", str(tree), "checkout", "--detach", "FETCH_HEAD"])
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                f"{source['name']}: unable to materialize pinned revision "
                f"{source['revision']}: {exc.output}"
            ) from exc
        actual = run(["git", "-C", str(tree), "rev-parse", "HEAD"])
        if actual != source["revision"]:
            raise ValueError(
                f"{source['name']} did not resolve to its pinned revision: "
                f"expected {source['revision']}, got {actual}"
            )
        report.append({"name": source["name"], "revision": actual, "path": str(tree)})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    sources = load_manifest(args.manifest)
    report = {
        "schema": 1,
        "manifest": str(args.manifest.resolve()),
        "sources": materialize(sources, args.destination),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"source_count": len(report["sources"]), "status": "pinned"}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

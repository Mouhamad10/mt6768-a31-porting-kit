#!/usr/bin/env python3
"""Extract bounded, ordered evidence events from Android/Linux boot logs. No repairs."""
import argparse
import json
import pathlib
import re

RULES = [
    ("kernel_fault", re.compile(r"Kernel panic - not syncing|Unable to handle kernel|Internal error: Oops|BUG: unable to handle kernel", re.I), "high"),
    ("tombstone", re.compile(r"Fatal signal [0-9]+|tombstoned|\\bSIG(SEGV|ABRT|BUS|ILL)\\b", re.I), "medium"),
    ("reboot", re.compile(r"reboot[, :]|shutdown_command|sys.powerctl|sec_reboot", re.I), "medium"),
    ("linker_missing", re.compile(r"cannot locate symbol|library .* not found|dlopen failed|CANNOT LINK EXECUTABLE", re.I), "medium"),
    ("selinux_denial", re.compile(r"avc: *denied|\\bSELinux.*denied", re.I), "low"),
    ("init_service", re.compile(r"Service .* (exited with status|failed)|init: .*failed", re.I), "low"),
    ("apex_failure", re.compile(r"APEX.*(fail|error)|apexd.*(fail|error)", re.I), "low"),
]


def _cluster(events):
    clusters = {}
    for event in events:
        key = (
            event["type"],
            re.sub(r"\\b(?:pid|PID)\\s*[:=]?\\s*\\d+\\b", "PID", event["text"]),
        )
        clusters.setdefault(key, []).append(event["line"])
    summary = [
        {
            "type": key[0],
            "fingerprint": key[1][:180],
            "count": len(lines),
            "first_line": lines[0],
            "last_line": lines[-1],
        }
        for key, lines in clusters.items()
    ]
    summary.sort(key=lambda item: item["first_line"])
    return summary


def extract(text, limit=240, max_events=10000):
    """Return at most max_events matches; mark truncation if another match exists."""
    if limit < 1:
        raise ValueError("limit must be positive")
    if max_events is not None and max_events < 1:
        raise ValueError("max_events must be positive or None")

    events = []
    truncated = False
    for line_number, line in enumerate(text.splitlines(), 1):
        matched = None
        for kind, regex, confidence in RULES:
            if regex.search(line):
                matched = {
                    "line": line_number,
                    "type": kind,
                    "confidence": confidence,
                    "text": line[:limit],
                }
                break
        if matched is None:
            continue
        if max_events is not None and len(events) >= max_events:
            truncated = True
            break
        events.append(matched)

    result = {
        "schema": "a31-boot-evidence-v1",
        "event_count": len(events),
        "events": events,
        "clusters": _cluster(events),
        "limitations": [
            "Line-based extraction, not causal proof.",
            "Log timestamps may be absent or incomparable; order uses input line numbers only.",
            "An event is not necessarily a root cause; teardown events may be collateral.",
            "No device changes or patch generation.",
        ],
    }
    if truncated:
        result["truncated"] = True
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log")
    parser.add_argument("--output", default="boot-evidence.json")
    parser.add_argument("--max-events", type=int, default=10000)
    args = parser.parse_args()
    if args.max_events < 1:
        parser.error("--max-events must be positive")

    result = extract(
        pathlib.Path(args.log).read_text(encoding="utf-8", errors="replace"),
        max_events=args.max_events,
    )
    pathlib.Path(args.output).write_text(
        json.dumps(result, indent=2) + "\\n", encoding="utf-8"
    )
    print(
        "Evidence events: %d; clusters: %d%s"
        % (
            result["event_count"],
            len(result["clusters"]),
            "; truncated at --max-events" if result.get("truncated") else "",
        )
    )


if __name__ == "__main__":
    main()

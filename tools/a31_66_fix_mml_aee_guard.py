#!/usr/bin/env python3
"""Add the missing non-AEE diagnostic path to the pinned native MML header."""

from __future__ import annotations

import argparse
from pathlib import Path


ANCHOR = """\
\t\t_aee_api(DB_OPT_MML_PQ, tag, fmt, ##args); \\
\t} while (0)
#endif
"""

REPLACEMENT = """\
\t\t_aee_api(DB_OPT_MML_PQ, tag, fmt, ##args); \\
\t} while (0)
#else
/* Preserve the fault report without pulling the vendor AEE stack into GKI. */
#define mml_pq_util_aee(module, fmt, args...) \\
\tpr_err("[mml_pq][%s] " fmt, module, ##args)
#endif
"""


def transform(source: str) -> str:
    if source.count("#define mml_pq_util_aee") != 1:
        raise ValueError("unexpected native MML PQ AEE definition count")
    if source.count(ANCHOR) != 1:
        raise ValueError("unexpected native MML PQ AEE guard")
    if "Preserve the fault report without pulling the vendor AEE stack" in source:
        raise ValueError("native MML PQ AEE fallback already present")
    result = source.replace(ANCHOR, REPLACEMENT, 1)
    if result.count("#define mml_pq_util_aee") != 2:
        raise ValueError("MML PQ AEE enabled/fallback definitions are incomplete")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("header", type=Path)
    args = parser.parse_args()
    original = args.header.read_text()
    args.header.write_text(transform(original))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

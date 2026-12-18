#!/usr/bin/env python3
"""Move the pinned MML buffer naming calls onto the native Linux 6.6 API."""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path


PINNED_SHA256 = "13292210446dc81f85b79bb1c19d06a2e0052c4fa6ecd032c8c82a29b410a43a"
VENDOR_INCLUDE = "#include <mtk_heap.h>\n"
VENDOR_CALL = "mtk_dma_buf_set_name("
NATIVE_CALL = "dma_buf_set_name("
NATIVE_CALL_RE = re.compile(r"(?<![A-Za-z0-9_])dma_buf_set_name\(")


def transform(source: str) -> str:
    if source.count(VENDOR_INCLUDE) != 1:
        raise ValueError("unexpected MTK heap include count")
    if source.count(VENDOR_CALL) != 2:
        raise ValueError("unexpected MTK dma-buf naming call count")
    if len(NATIVE_CALL_RE.findall(source)) != 0:
        raise ValueError("native dma-buf naming API already present")
    result = source.replace(VENDOR_INCLUDE, "", 1).replace(VENDOR_CALL, NATIVE_CALL)
    if VENDOR_INCLUDE in result or VENDOR_CALL in result:
        raise ValueError("MTK heap naming dependency remains")
    if len(NATIVE_CALL_RE.findall(result)) != 2:
        raise ValueError("native dma-buf naming conversion is incomplete")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--allow-fixture", action="store_true")
    args = parser.parse_args()
    original = args.source.read_text()
    digest = hashlib.sha256(original.encode()).hexdigest()
    if not args.allow_fixture and digest != PINNED_SHA256:
        raise ValueError(f"pinned MML buffer source drift: {digest}")
    args.source.write_text(transform(original))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

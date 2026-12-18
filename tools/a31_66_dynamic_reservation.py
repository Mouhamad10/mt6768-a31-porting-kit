"""Offline reserved-memory feasibility; never predicts bootloader placement."""


def feasible_ranges(size, alignment, banks, fixed, alloc_ranges=None):
    """Return half-open free intervals capable of holding an aligned allocation.

    All input intervals are half-open physical address pairs. Each request is
    evaluated independently; simultaneous allocation is not established.
    """
    if size <= 0 or alignment <= 0 or alignment & (alignment - 1):
        raise ValueError('invalid size or alignment')
    banks, fixed = list(banks), list(fixed)
    allowed = banks if alloc_ranges is None else list(alloc_ranges)
    for start, end in banks + fixed + allowed:
        if not 0 <= start < end <= 2**64:
            raise ValueError('invalid physical interval')
    result = set()
    for lo, hi in banks:
        for a, b in allowed:
            spans = [(max(lo, a), min(hi, b))]
            for x, y in fixed:
                spans = [(p, q) for l, h in spans for p, q in
                         ((l, min(h, x)), (max(l, y), h)) if p < q]
            for l, h in spans:
                start = (l + alignment - 1) & -alignment
                if start + size <= h:
                    result.add((start, h))
    return sorted(result)

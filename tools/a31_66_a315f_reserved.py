"""Restore only the fixed A315F modem exception dump reservation.

Stock DT SHA256 2a8663e228412eed4784156da1afb3edbc8408ec190642b459e54b48efd231a7.
"""
from pathlib import Path
import struct
from a31_66_boot_memory_gate import memory, parse, check, cell, CCCI, RESERVED

BASE, SIZE = 0x4ae3e000, 0x1c2000


def restore(data):
    h, nodes, ends, names = parse(data)
    check(data[h[4]:h[2]] == bytes(16), "unexpected memreserve")
    check(nodes["/"]["compatible"] == b"samsung,a31\0mediatek,MT6768\0" and
          nodes["/mmc@11230000"]["samsung,a31-stock-bootdevice-name"] == b"",
          "expected first-stage tree")
    regions, fixed, dynamic = memory(nodes)
    check(regions == [(1073741824, 1046499328)], "unexpected RAM")
    check(CCCI not in nodes, "duplicate dump reservation")
    props = {"compatible": b"mediatek,ccci-md-ee-dump\0",
             "reg": struct.pack(">QQ", BASE, SIZE)}
    def pad(v):
        return v + bytes(-len(v) % 4)
    node = cell(1) + pad(CCCI.split("/")[-1].encode() + b"\0")
    for key, value in props.items():
        offset = names.index(key.encode() + b"\0")
        node += cell(3) + cell(len(value)) + cell(offset) + pad(value)
    node += cell(2)
    pos = ends[RESERVED]
    result = bytearray(data[:pos] + node + data[pos:])
    for i in (1, 3, 9):
        h[i] += len(node)
    struct.pack_into(">10I", result, 0, *h)
    actual = parse(bytes(result))[1]
    check(actual == {**nodes, CCCI: props}, "unexpected DT mutation")
    new_regions, new_fixed, new_dynamic = memory(actual)
    check(new_regions == regions and new_dynamic == dynamic and
          sorted(new_fixed) == sorted(fixed + [(CCCI, BASE, SIZE)]), "reservation delta")
    return bytes(result)


if __name__ == "__main__":
    base = Path("reports/mt6768-a315f-first-stage.dtb")
    Path("reports/mt6768-a315f-reserved.dtb").write_bytes(restore(base.read_bytes()))

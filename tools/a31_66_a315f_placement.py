"""A315F-only source build. Preserve the boot-v2 addresses and verify the ARM64 contract."""
import json
import re
import sys
from pathlib import Path
from a31_66_boot_memory_gate import arm64_header, aligned, memory, parse, overlap, sha


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def configure(source):
    pattern = r"(?m)^(\s*\.quad\s+)0(\s*// Image load offset from start of RAM, little-endian\s*)$"
    result, count = re.subn(pattern, r"\g<1>0x80000\g<2>", source)
    require(count == 1, "unexpected ARM64 header source")
    return result


def verify(image, dt, config):
    offset, size, flags = arm64_header(image)
    require(offset == 0x80000 and aligned(0x40080000, offset), "A315F load offset")
    for key in ("RELOCATABLE", "RANDOMIZE_BASE", "ARM64_4K_PAGES"):
        require("CONFIG_" + key + "=y" in config.splitlines(), key)
    regions, fixed, dynamic = memory(parse(dt)[1])
    require((0x40000000, 1046499328) in regions, "RAM base")
    require(0x40080000 + size <= 0x47c80000, "ramdisk overlap")
    for path, addr, length in fixed:
        require(not overlap(0x40080000, size, addr, length), path)
    return dict(image_sha256=sha(image), dt_sha256=sha(dt), text_offset=hex(offset),
                effective_bytes=size, flags=flags, dynamic_unresolved=dynamic,
                header_alignment=True, physical_placement_verified=False, flashable=False)


if __name__ == "__main__":
    evidence = json.loads(Path("sources/a31-6.6-load-address-evidence.json").read_text())
    for profile in ("stock", "working_legacy"):
        entry = evidence[profile]
        require(entry["kernel_addr"] == "0x40080000" and entry["text_offset"] == "0x80000"
                and entry["ramdisk_addr"] == "0x47c80000", profile)
    kernel = Path(sys.argv[2])
    if sys.argv[1] == "configure":
        path = kernel / "arch/arm64/kernel/head.S"
        path.write_text(configure(path.read_text()))
    elif sys.argv[1] == "verify":
        report = verify((kernel / "arch/arm64/boot/Image").read_bytes(),
                        Path("reports/mt6768-a315f-reserved.dtb").read_bytes(),
                        (kernel / ".config").read_text())
        Path("reports/a315f-placement.json").write_text(json.dumps(report, indent=2) + "\n")
    else:
        raise ValueError("unknown action")

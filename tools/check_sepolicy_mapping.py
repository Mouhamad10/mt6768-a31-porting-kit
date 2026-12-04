#!/usr/bin/env python3
"""Check whether a GSI/system image contains the SELinux mapping required by vendor.

Read-only diagnostic. Inspection failures are reported separately from a genuinely
missing mapping: an unreadable image must never be reported as a compatibility gap.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MAPPING_RE = re.compile(r"^(\\d+)\\.0\\.cil$")


def detect_fs(img: Path) -> str:
    with open(img, "rb") as f:
        data = f.read(2048)
    if data[1024:1028] == bytes.fromhex("e2e1f5e0"):
        return "erofs"
    if data[1080:1082] == bytes.fromhex("53ef"):
        return "ext4"
    return "unknown"


def _run_debugfs(command: str, img: Path) -> str:
    if not shutil.which("debugfs"):
        raise RuntimeError("debugfs not found; install e2fsprogs")
    try:
        result = subprocess.run(
            ["debugfs", "-R", command, str(img)],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"debugfs failed while running {command!r}: {exc}") from exc
    output = (result.stdout or "") + (result.stderr or "")
    if result.returncode != 0:
        raise RuntimeError(
            f"debugfs command {command!r} failed (exit {result.returncode}): "
            f"{output.strip()}"
        )
    return output


def list_mapping_ext4(img: Path) -> list[str]:
    # Validate that debugfs can read the image before interpreting a missing
    # mapping directory as a real compatibility finding.
    stats = _run_debugfs("stats", img)
    if "Filesystem UUID:" not in stats:
        raise RuntimeError(
            "debugfs did not return valid ext4 filesystem statistics; "
            "refusing to classify the mapping as missing"
        )

    stat = _run_debugfs("stat /etc/selinux/mapping", img)
    if "File not found by ext2_lookup" in stat or "No such file or directory" in stat:
        return []
    if "Inode:" not in stat:
        raise RuntimeError(
            "could not determine whether /etc/selinux/mapping exists: " + stat.strip()
        )
    if not re.search(r"Type:\\s+directory", stat):
        raise RuntimeError("/etc/selinux/mapping exists but is not a directory")

    listing = _run_debugfs("ls -l /etc/selinux/mapping", img)
    names = []
    for line in listing.splitlines():
        parts = line.split()
        if parts and MAPPING_RE.match(parts[-1]):
            names.append(parts[-1])
    return sorted(set(names))


def list_mapping_erofs(img: Path) -> list[str]:
    if not shutil.which("fsck.erofs"):
        raise RuntimeError("fsck.erofs not found; install erofs-utils")
    with tempfile.TemporaryDirectory(prefix="a31-sepolicy-") as tmp:
        try:
            result = subprocess.run(
                ["fsck.erofs", f"--extract={tmp}",
                 "--path=/etc/selinux/mapping", str(img)],
                capture_output=True, text=True, timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"fsck.erofs extraction failed: {exc}") from exc
        if result.returncode != 0:
            raise RuntimeError(
                "fsck.erofs could not inspect /etc/selinux/mapping "
                f"(exit {result.returncode}): {(result.stderr or result.stdout).strip()}"
            )
        mapping_dir = Path(tmp) / "etc" / "selinux" / "mapping"
        if not mapping_dir.exists():
            # A successful extraction with no output path means the directory
            # is absent; a failed extraction is handled above as an error.
            return []
        if not mapping_dir.is_dir():
            raise RuntimeError("extracted /etc/selinux/mapping is not a directory")
        return sorted(p.name for p in mapping_dir.iterdir()
                      if p.is_file() and MAPPING_RE.match(p.name))


def list_mapping_dir(root: Path) -> list[str]:
    mapping_dir = root / "etc" / "selinux" / "mapping"
    if not mapping_dir.exists():
        return []
    if not mapping_dir.is_dir():
        raise RuntimeError(f"mapping path is not a directory: {mapping_dir}")
    try:
        return sorted(p.name for p in mapping_dir.iterdir()
                      if p.is_file() and MAPPING_RE.match(p.name))
    except OSError as exc:
        raise RuntimeError(f"cannot read mapping directory {mapping_dir}: {exc}") from exc


def main() -> None:
    if len(sys.argv) != 3:
        print(__doc__)
        raise SystemExit(1)
    vendor_vers = sys.argv[1].strip()
    if not re.fullmatch(r"\\d+(?:\\.0)?", vendor_vers):
        print(f"'{vendor_vers}' does not look like a plat_sepolicy_vers.txt value (e.g. 31.0)")
        raise SystemExit(1)
    needed = f"{vendor_vers.split('.')[0]}.0.cil"
    target = Path(sys.argv[2])
    if not target.exists():
        print(f"not found: {target}")
        raise SystemExit(1)

    try:
        if target.is_dir():
            found = list_mapping_dir(target)
        else:
            fs = detect_fs(target)
            print(f"detected image type: {fs}")
            if fs == "ext4":
                found = list_mapping_ext4(target)
            elif fs == "erofs":
                found = list_mapping_erofs(target)
            else:
                print("could not identify filesystem (not ext4/erofs) - pass an extracted directory instead")
                raise SystemExit(1)
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: unable to inspect SELinux mapping: {exc}", file=sys.stderr)
        raise SystemExit(3) from exc

    print(f"vendor needs mapping file: {needed}")
    print(f"mapping files found on target ({len(found)}): {', '.join(found) or '(none found)'}")
    if needed in found:
        print(f"OK: {needed} is present - this is not a sepolicy mapping gap.")
        raise SystemExit(0)
    print(
        f"MISSING: {needed} is NOT present on the target. The inspected system tree "
        "does not contain the mapping declared by this vendor. Confirm the exact "
        "split-policy inputs and Android release before deciding on a manual remedy."
    )
    raise SystemExit(2)


if __name__ == "__main__":
    main()

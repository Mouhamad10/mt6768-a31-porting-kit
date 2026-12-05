#!/usr/bin/env python3
"""Read-only extraction of ext4/EROFS system images into a fresh destination tree."""
import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

try:
    from .tree_metadata import copy_root_metadata
except ImportError:
    from tree_metadata import copy_root_metadata


def detect(path):
    # System images can be several gigabytes; read only the filesystem magic.
    with pathlib.Path(path).open("rb") as stream:
        stream.seek(1080)
        ext_magic = stream.read(2)
        stream.seek(1024)
        erofs_magic = stream.read(4)
    if ext_magic == bytes.fromhex("53ef"):
        return "ext4"
    if erofs_magic == bytes.fromhex("e2e1f5e0"):
        return "erofs"
    return "unknown"


def extract_mounted(image, destination, filesystem):
    if filesystem not in ("ext4", "erofs"):
        raise ValueError("read-only mount extraction supports only ext4 and EROFS")
    if os.geteuid() != 0:
        raise RuntimeError(f"{filesystem.upper()} tree extraction requires root for a read-only mount; run with sudo")
    mount_tool = shutil.which("mount")
    umount_tool = shutil.which("umount")
    copy_tool = shutil.which("cp")
    if not mount_tool or not umount_tool or not copy_tool:
        raise RuntimeError("mount, umount and cp are required for metadata-preserving extraction")

    mountpoint = pathlib.Path(tempfile.mkdtemp(prefix=f".{filesystem}-extract-", dir=str(destination.parent)))
    mounted = False
    try:
        options = "loop,ro,noload" if filesystem == "ext4" else "loop,ro"
        result = subprocess.run(
            [mount_tool, "-t", filesystem, "-o", options, str(image), str(mountpoint)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if result.returncode:
            raise RuntimeError(f"read-only {filesystem} mount failed: " + result.stderr[-4000:])
        mounted = True

        result = subprocess.run(
            [copy_tool, "-a", "--", str(mountpoint) + "/.", str(destination) + "/"],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if result.returncode:
            raise RuntimeError(f"metadata-preserving {filesystem} copy failed: " + result.stderr[-4000:])

        # cp -a copies descendants; restore the mounted filesystem root metadata too.
        copy_root_metadata(mountpoint, destination)
    finally:
        if mounted:
            result = subprocess.run(
                [umount_tool, str(mountpoint)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            if result.returncode:
                raise RuntimeError(f"{filesystem} extraction unmount failed: " + result.stderr[-4000:])
        shutil.rmtree(mountpoint, ignore_errors=True)


def extract_erofs(image, destination):
    """Compatibility wrapper retained for existing callers/tests."""
    return extract_mounted(image, destination, "erofs")


def extract_ext4(image, destination):
    return extract_mounted(image, destination, "ext4")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("destination")
    args = parser.parse_args()

    image = pathlib.Path(args.image).resolve()
    destination_arg = pathlib.Path(args.destination)
    if destination_arg.is_symlink():
        raise SystemExit("destination must not be a symlink")
    destination = destination_arg.resolve()

    if not image.is_file():
        raise SystemExit("image file not found")
    if destination.exists():
        if not destination.is_dir():
            raise SystemExit("destination must be a directory")
        if any(destination.iterdir()):
            raise SystemExit("destination must be absent or empty")
    destination.mkdir(parents=True, exist_ok=True)

    filesystem = detect(image)
    if filesystem in ("ext4", "erofs"):
        try:
            extract_mounted(image, destination, filesystem)
        except Exception as exc:
            raise SystemExit(f"{filesystem.upper()} extraction failed: " + str(exc))
    else:
        raise SystemExit("unsupported/unknown filesystem; convert Android sparse/compressed image first")

    print(f"Extracted {filesystem} image tree with a read-only mount and metadata-preserving copy to {destination}.")


if __name__ == "__main__":
    main()

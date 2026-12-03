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


def extract_erofs(image, destination):
    if os.geteuid() != 0:
        raise RuntimeError("EROFS tree extraction requires root to mount the image read-only; run with sudo")
    mount_tool = shutil.which("mount")
    umount_tool = shutil.which("umount")
    copy_tool = shutil.which("cp")
    if not mount_tool or not umount_tool or not copy_tool:
        raise RuntimeError("mount, umount and cp are required for EROFS tree extraction")

    mountpoint = pathlib.Path(tempfile.mkdtemp(prefix=".erofs-extract-", dir=str(destination.parent)))
    mounted = False
    try:
        result = subprocess.run(
            [mount_tool, "-t", "erofs", "-o", "loop,ro", str(image), str(mountpoint)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if result.returncode:
            raise RuntimeError("read-only EROFS mount failed: " + result.stderr[-4000:])
        mounted = True

        result = subprocess.run(
            [copy_tool, "-a", "--", str(mountpoint) + "/.", str(destination) + "/"],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if result.returncode:
            raise RuntimeError("metadata-preserving EROFS copy failed: " + result.stderr[-4000:])

        # cp -a copies descendants; restore the mounted filesystem root metadata too.
        copy_root_metadata(mountpoint, destination)
    finally:
        if mounted:
            result = subprocess.run(
                [umount_tool, str(mountpoint)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            if result.returncode:
                raise RuntimeError("EROFS extraction unmount failed: " + result.stderr[-4000:])
        shutil.rmtree(mountpoint, ignore_errors=True)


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
    if filesystem == "ext4":
        tool = shutil.which("debugfs")
        if not tool:
            raise SystemExit("debugfs missing; install e2fsprogs")
        command = [tool, "-R", f"rdump / {destination}", str(image)]
        result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode:
            print(result.stdout)
            print(result.stderr, file=sys.stderr)
            raise SystemExit(result.returncode)
    elif filesystem == "erofs":
        try:
            extract_erofs(image, destination)
        except Exception as exc:
            raise SystemExit("EROFS extraction failed: " + str(exc))
    else:
        raise SystemExit("unsupported/unknown filesystem; convert Android sparse/compressed image first")

    print(f"Extracted read-only {filesystem} image tree to {destination}. Verify metadata before use.")


if __name__ == "__main__":
    main()

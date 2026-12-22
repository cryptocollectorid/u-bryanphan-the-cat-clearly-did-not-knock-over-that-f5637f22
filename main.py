#!/usr/bin/env python3
"""The Cat Clearly Did Not Knock Over That Mug.

Writes the bundled entry image to /output/entry.png after validating that
it is a whole PNG, exactly 1024x1024 and at most 1 MiB. Standard library
only; no network, no dependencies.
"""

import binascii
import os
import struct
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent / "entry.png"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXPECTED_WIDTH = 1024
EXPECTED_HEIGHT = 1024
MAX_BYTES = 1024 * 1024  # 1 MiB


class EntryError(ValueError):
    pass


def validate_png(path):
    """Check signature, IHDR, every chunk CRC, dimensions, size and IEND."""
    data = path.read_bytes()
    size = len(data)
    if size == 0:
        raise EntryError("entry.png is empty")
    if size > MAX_BYTES:
        raise EntryError(f"entry.png is {size} bytes, over the 1 MiB limit")
    if not data.startswith(PNG_SIGNATURE):
        raise EntryError("entry.png does not start with the PNG signature")

    pos = len(PNG_SIGNATURE)
    width = height = None
    seen_ihdr = False
    seen_iend = False
    first = True
    while pos < size:
        if pos + 8 > size:
            raise EntryError("truncated PNG chunk header")
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        kind = data[pos + 4:pos + 8]
        end = pos + 8 + length
        if end + 4 > size:
            raise EntryError(f"truncated PNG chunk {kind!r}")
        payload = data[pos + 8:end]
        (stored_crc,) = struct.unpack(">I", data[end:end + 4])
        actual_crc = binascii.crc32(kind + payload) & 0xFFFFFFFF
        if actual_crc != stored_crc:
            raise EntryError(f"CRC mismatch in PNG chunk {kind!r}")
        if first and kind != b"IHDR":
            raise EntryError("first PNG chunk is not IHDR")
        first = False
        if kind == b"IHDR":
            if seen_ihdr:
                raise EntryError("duplicate IHDR chunk")
            if length != 13:
                raise EntryError("IHDR chunk has wrong length")
            width, height = struct.unpack(">II", payload[:8])
            seen_ihdr = True
        elif kind == b"IEND":
            seen_iend = True
            pos = end + 4
            break
        pos = end + 4

    if not seen_ihdr:
        raise EntryError("PNG has no IHDR chunk")
    if not seen_iend:
        raise EntryError("PNG has no IEND chunk (file is not whole)")
    if pos != size:
        raise EntryError("trailing bytes after IEND chunk")
    if (width, height) != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
        raise EntryError(
            f"entry.png is {width}x{height}, expected "
            f"{EXPECTED_WIDTH}x{EXPECTED_HEIGHT}"
        )
    return width, height, size


def write_atomically(src, dest):
    """Copy src to dest via a temp file in the same directory, re-validate."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        tmp.write_bytes(src.read_bytes())
        validate_png(tmp)  # never publish a copy that fails the gate checks
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def main():
    if not SRC.is_file():
        print(f"error: bundled entry image missing: {SRC}", file=sys.stderr)
        return 1
    try:
        width, height, size = validate_png(SRC)
    except EntryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    candidates = [Path("/output/entry.png"), Path.cwd() / "entry.png"]
    failures = []
    for dest in candidates:
        if dest.resolve() == SRC.resolve():
            print(f"entry already at {dest}: {width}x{height} PNG, {size} bytes")
            return 0
        try:
            write_atomically(SRC, dest)
        except (OSError, EntryError) as exc:
            failures.append(f"{dest}: {exc}")
            continue
        if failures:
            print(f"note: primary destination failed ({failures[0]}); used fallback")
        print(f"wrote {dest}: {width}x{height} PNG, {size} bytes")
        return 0

    print("error: could not write entry.png anywhere:", file=sys.stderr)
    for failure in failures:
        print(f"  - {failure}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

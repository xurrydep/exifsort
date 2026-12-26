"""Minimal stdlib-only reader for EXIF DateTime tags in JPEG files."""

from __future__ import annotations

import struct
from datetime import datetime
from pathlib import Path
from typing import Optional

_APP1_MARKER = 0xFFE1
_TIFF_LITTLE = b"II"
_TIFF_BIG = b"MM"
_EXIF_IFD_TAG = 0x8769
_DATE_TAGS = (0x9003, 0x9004, 0x0132)  # DateTimeOriginal, DateTimeDigitized, DateTime
_TYPE_ASCII = 2


def _parse_ascii_date(raw: bytes) -> Optional[datetime]:
    text = raw.split(b"\0", 1)[0].decode("ascii", errors="ignore").strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _read_ifd(
    data: bytes,
    tiff_start: int,
    offset: int,
    endian: str,
    wanted_tags: tuple[int, ...],
) -> tuple[dict[int, bytes], Optional[int]]:
    """Read selected ASCII tags from one IFD and return the ExifIFD pointer."""
    values: dict[int, bytes] = {}
    pos = tiff_start + offset
    if pos + 2 > len(data):
        return values, None
    count = struct.unpack_from(endian + "H", data, pos)[0]
    pos += 2
    if pos + count * 12 > len(data):
        return values, None

    exif_ifd = None
    for _ in range(count):
        tag, field_type, value_count, value_field = struct.unpack_from(
            endian + "HHII", data, pos
        )
        pos += 12
        if tag == _EXIF_IFD_TAG:
            exif_ifd = value_field
        if tag not in wanted_tags or field_type != _TYPE_ASCII:
            continue
        if value_count <= 4:
            raw = struct.pack(endian + "I", value_field)[:value_count]
        else:
            start = tiff_start + value_field
            if start + value_count > len(data):
                continue
            raw = data[start : start + value_count]
        values[tag] = raw
    return values, exif_ifd


def read_exif_date(path: Path | str) -> Optional[datetime]:
    """Return the capture date from JPEG EXIF metadata, or ``None``.

    Checks DateTimeOriginal, DateTimeDigitized and DateTime in that order.
    Never raises on malformed or non-JPEG input.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if len(data) < 12 or data[:2] != b"\xff\xd8":
        return None

    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            break
        marker = struct.unpack_from(">H", data, pos)[0]
        if marker == 0xFFD9 or marker == 0xFFDA:  # EOI / SOS: metadata ended
            break
        if marker == 0xFFFF:
            pos += 1
            continue
        if pos + 4 > len(data):
            break
        seg_len = struct.unpack_from(">H", data, pos + 2)[0]
        if seg_len < 2 or pos + 2 + seg_len > len(data):
            break
        payload_start = pos + 4
        payload_end = pos + 2 + seg_len
        if marker == _APP1_MARKER and data[payload_start : payload_start + 6] == b"Exif\0\0":
            tiff_start = payload_start + 6
            if tiff_start + 8 > len(data):
                return None
            order = data[tiff_start : tiff_start + 2]
            if order == _TIFF_LITTLE:
                endian = "<"
            elif order == _TIFF_BIG:
                endian = ">"
            else:
                return None
            if struct.unpack_from(endian + "H", data, tiff_start + 2)[0] != 42:
                return None
            ifd0_offset = struct.unpack_from(endian + "I", data, tiff_start + 4)[0]
            ifd0, exif_ifd = _read_ifd(data, tiff_start, ifd0_offset, endian, _DATE_TAGS)
            if exif_ifd is not None:
                exif_values, _ = _read_ifd(
                    data, tiff_start, exif_ifd, endian, _DATE_TAGS
                )
                merged = {**ifd0, **exif_values}
            else:
                merged = ifd0
            for tag in _DATE_TAGS:
                if tag in merged:
                    parsed = _parse_ascii_date(merged[tag])
                    if parsed is not None:
                        return parsed
            return None
        pos = payload_end
    return None

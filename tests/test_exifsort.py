"""Unit and end-to-end tests for exifsort (stdlib only)."""

from __future__ import annotations

import io
import json
import os
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

from exifsort.cli import main
from exifsort.exif import read_exif_date
from exifsort.organizer import build_plan, execute_plan


def make_jpeg_with_exif(date_str: str = "2024:05:12 14:30:00") -> bytes:
    """Build a minimal valid JPEG with an EXIF DateTimeOriginal tag."""
    tiff = bytearray(b"II" + struct.pack("<HI", 42, 8))
    exif_ifd_offset = 8 + 2 + 12 + 4
    tiff += struct.pack("<H", 1)
    tiff += struct.pack("<HHII", 0x8769, 4, 1, exif_ifd_offset)
    tiff += struct.pack("<I", 0)

    date_bytes = date_str.encode("ascii") + b"\0"
    value_offset = exif_ifd_offset + 2 + 12 + 4
    tiff += struct.pack("<H", 1)
    tiff += struct.pack("<HHII", 0x9003, 2, len(date_bytes), value_offset)
    tiff += struct.pack("<I", 0)
    tiff += date_bytes

    payload = b"Exif\0\0" + bytes(tiff)
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", 2 + len(payload)) + payload + b"\xff\xd9"


class ExifsortTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, relative: str, data: bytes, mtime: float | None = None) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def test_read_exif_date(self) -> None:
        jpeg = self.write("photo.jpg", make_jpeg_with_exif())
        self.assertEqual(read_exif_date(jpeg), datetime(2024, 5, 12, 14, 30, 0))
        plain = self.write("plain.jpg", b"\xff\xd8\xff\xd9")
        self.assertIsNone(read_exif_date(plain))
        self.assertIsNone(read_exif_date(self.root / "missing.jpg"))

    def test_plan_uses_exif_and_mtime(self) -> None:
        self.write("photo.jpg", make_jpeg_with_exif(), mtime=1_600_000_000)
        self.write("clip.mp4", b"not a jpeg", mtime=1_700_000_000)
        self.write("notes.txt", b"ignore me")

        plan = build_plan([self.root])
        self.assertEqual(len(plan.plans), 2)
        self.assertEqual(plan.skipped, 1)
        by_name = {p.source.name: p for p in plan.plans}
        self.assertEqual(by_name["photo.jpg"].date_source, "exif")
        self.assertTrue(by_name["photo.jpg"].destination.as_posix().endswith("2024/05/photo.jpg"))
        self.assertEqual(by_name["clip.mp4"].date_source, "mtime")
        self.assertEqual(by_name["clip.mp4"].date, datetime.fromtimestamp(1_700_000_000))

    def test_fallback_skip_and_patterns(self) -> None:
        self.write("photo.jpg", make_jpeg_with_exif())
        self.write("clip.mp4", b"x", mtime=1_700_000_000)
        plan = build_plan([self.root], fallback="skip", pattern="YYYY/MM/DD")
        self.assertEqual(len(plan.plans), 1)
        self.assertEqual(plan.no_date, 1)
        self.assertTrue(plan.plans[0].destination.as_posix().endswith("2024/05/12/photo.jpg"))

        dated = build_plan([self.root], name_mode="dated")
        self.assertTrue(any("20240512_143000_" in p.destination.name for p in dated.plans))

    def test_collision_safe_names(self) -> None:
        self.write("a/photo.jpg", make_jpeg_with_exif())
        self.write("b/photo.jpg", make_jpeg_with_exif())
        plan = build_plan([self.root])
        destinations = [p.destination.name for p in plan.plans]
        self.assertEqual(len(set(destinations)), 2)
        self.assertIn("photo.jpg", destinations)
        self.assertIn("photo_1.jpg", destinations)

    def test_execute_copy_and_move(self) -> None:
        source = self.write("photo.jpg", make_jpeg_with_exif())
        dest = self.root / "out"
        plan = build_plan([source], destination=dest)
        self.assertEqual(execute_plan(plan.plans, mode="copy"), [])
        self.assertTrue(source.exists())
        self.assertTrue((dest / "2024/05/photo.jpg").exists())

        self.assertEqual(execute_plan(plan.plans, mode="move"), [])
        self.assertFalse(source.exists())

    def test_cli_dry_run_json_and_copy(self) -> None:
        self.write("photo.jpg", make_jpeg_with_exif())
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main(["--json", str(self.root)])
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["summary"]["planned"], 1)
        self.assertEqual(payload["action"]["mode"], "report")
        self.assertTrue((self.root / "photo.jpg").exists())

        with redirect_stdout(io.StringIO()):
            code = main(["--copy", "--yes", "--json", str(self.root)])
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "2024/05/photo.jpg").exists())
        self.assertTrue((self.root / "photo.jpg").exists())


if __name__ == "__main__":
    unittest.main()

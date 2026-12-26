# exifsort

**Dependency-free photo and video organizer based on EXIF capture date.**

`exifsort` sorts your photos and videos into `YYYY/MM` (or `YYYY/MM/DD`) folders using the EXIF `DateTimeOriginal` tag embedded in JPEG files, falling back to file modification time when EXIF is missing. **Report-only by default** — nothing is moved or copied until you pass `--move` or `--copy`.

## Why exifsort?

- **Zero external dependencies:** Includes a minimal stdlib-only JPEG EXIF reader (handles little- and big-endian TIFF, IFD0 and ExifIFD).
- **Safe by default:** Preview the exact plan first; no file touches until explicitly confirmed.
- **Collision-safe:** Duplicate filenames get `_1`, `_2`, ... suffixes instead of overwriting anything.
- **Flexible:** In-place organization or `--destination`, original or timestamp-prefixed filenames, copy or move.
- **Cross-platform:** Windows, macOS and Linux.

## Installation

```bash
git clone https://github.com/xurrydep/exifsort.git
cd exifsort
python -m pip install .
```

Or run without installing:

```bash
python -m exifsort.cli --help
```

> On some Windows setups the Python launcher is `py -3` instead of `python`.

## Usage

Preview what would happen (dry run):

```bash
exifsort ~/Pictures
```

Example output:

```text
exifsort: 3 file(s) planned (2 EXIF, 1 mtime) | 12.4 MiB | DRY RUN

  IMG_1024.jpg                 [exif 2024-05-12] -> 2024/05/IMG_1024.jpg
  IMG_1025.jpg                 [exif 2024-05-12] -> 2024/05/IMG_1025.jpg
  VID_0031.mp4                 [mtime 2024-06-03] -> 2024/06/VID_0031.mp4
```

Apply the organization:

```bash
exifsort ~/Pictures --move                # asks for confirmation
exifsort ~/Pictures --move -y             # skip confirmation
```

Copy into another library instead of moving:

```bash
exifsort ~/Downloads --destination ~/Pictures --copy --name dated
```

Daily folders and JSON output:

```bash
exifsort ~/Pictures --pattern YYYY/MM/DD --json > plan.json
```

## Options

| Option | Description |
| --- | --- |
| `ROOT [ROOT ...]` | Directory or file(s) to organize (default: `.`) |
| `--destination DIR` | Target root folder (default: organize in-place) |
| `--pattern {YYYY/MM,YYYY/MM/DD,YYYY-MM}` | Date folder layout (default: `YYYY/MM`) |
| `--fallback {mtime,skip}` | When EXIF is absent: use modification time or skip (default: `mtime`) |
| `--name {original,dated}` | Keep filename or prefix with `YYYYMMDD_HHMMSS_` (default: `original`) |
| `--extensions LIST` | Comma-separated extensions to include |
| `--exclude PATTERN` | Exclude matching name/path component (repeatable) |
| `--move` | Move files into date folders |
| `--copy` | Copy files into date folders |
| `-y, --yes` | Skip confirmation prompt |
| `--json` | Print machine-readable JSON plan/report |
| `-q, --quiet` | Suppress human-readable output |
| `-v, --version` | Show version |

**Exit codes:** `0` success · `1` error · `2` invalid usage · `130` cancelled.

### Supported date sources

| Source | Formats |
| --- | --- |
| EXIF `DateTimeOriginal` / `DateTimeDigitized` / `DateTime` | JPEG (`.jpg`, `.jpeg`) |
| File modification time (`--fallback mtime`) | PNG, HEIC, WebP, TIFF, MP4, MOV, and any file matching `--extensions` |

## Development and tests

```bash
python -m unittest discover -s tests -v
```

```text
exifsort/
├── exifsort/
│   ├── __init__.py
│   ├── exif.py       # minimal stdlib JPEG EXIF date reader
│   ├── organizer.py  # planning and collision-safe move/copy
│   └── cli.py        # command-line interface
├── tests/
│   └── test_exifsort.py
├── pyproject.toml
├── LICENSE
└── README.md
```

Bug reports and format requests are welcome.

## License

MIT — see [LICENSE](LICENSE) for details.

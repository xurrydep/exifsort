"""Plan and execute date-based photo/video organization."""

from __future__ import annotations

import fnmatch
import os
import shutil
import stat
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Sequence, Set, Tuple

from .exif import read_exif_date

DEFAULT_EXTENSIONS: Tuple[str, ...] = (
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif",
    ".tif", ".tiff", ".bmp", ".dng", ".cr2", ".nef", ".arw",
    ".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm",
)
PATTERNS = {
    "YYYY/MM": "%Y/%m",
    "YYYY/MM/DD": "%Y/%m/%d",
    "YYYY-MM": "%Y-%m",
}
NAME_MODES = ("original", "dated")
FALLBACKS = ("mtime", "skip")
ErrorCallback = Optional[Callable[[str], None]]


@dataclass(frozen=True)
class MovePlan:
    """One file's planned destination."""

    source: Path
    destination: Path
    date: datetime
    date_source: str  # "exif" or "mtime"


@dataclass
class PlanResult:
    """Aggregated plan produced by :func:`build_plan`."""

    plans: List[MovePlan] = field(default_factory=list)
    skipped: int = 0
    no_date: int = 0
    errors: List[str] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        total = 0
        for plan in self.plans:
            try:
                total += plan.source.stat().st_size
            except OSError:
                pass
        return total


def _is_excluded(name: str, patterns: Sequence[str]) -> bool:
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)


def _walk(root: Path, excludes: Sequence[str]) -> Iterable[Path]:
    stack = [root]
    visited: Set[Tuple[int, int]] = set()
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as iterator:
                entries = list(iterator)
        except OSError as exc:
            yield current  # caller reports the error when stat/opening
            continue
        for entry in entries:
            if _is_excluded(entry.name, excludes):
                continue
            try:
                entry_stat = os.stat(entry.path, follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISDIR(entry_stat.st_mode):
                key = (entry_stat.st_dev, entry_stat.st_ino)
                if key not in visited:
                    visited.add(key)
                    stack.append(Path(entry.path))
            elif stat.S_ISREG(entry_stat.st_mode):
                yield Path(entry.path)


def _unique_destination(
    candidate: Path,
    source: Path,
    used: Set[str],
) -> Path:
    key = str(candidate.resolve())
    if key not in used and (not candidate.exists() or candidate.resolve() == source.resolve()):
        used.add(key)
        return candidate
    counter = 1
    while True:
        alt = candidate.with_name(f"{candidate.stem}_{counter}{candidate.suffix}")
        key = str(alt.resolve())
        if key not in used and not alt.exists():
            used.add(key)
            return alt
        counter += 1


def build_plan(
    roots: Iterable[Path | str],
    *,
    destination: Optional[Path | str] = None,
    pattern: str = "YYYY/MM",
    fallback: str = "mtime",
    name_mode: str = "original",
    extensions: Sequence[str] = DEFAULT_EXTENSIONS,
    excludes: Sequence[str] = (),
) -> PlanResult:
    """Compute collision-safe destinations without touching any file."""
    if pattern not in PATTERNS:
        raise ValueError(f"Invalid pattern: {pattern!r}")
    if fallback not in FALLBACKS:
        raise ValueError(f"Invalid fallback: {fallback!r}")
    if name_mode not in NAME_MODES:
        raise ValueError(f"Invalid name mode: {name_mode!r}")

    result = PlanResult()
    allowed = {ext.lower() for ext in extensions}
    used: Set[str] = set()
    seen_sources: Set[str] = set()
    dest_root = Path(destination).resolve() if destination else None

    for root_arg in roots:
        root = Path(root_arg)
        base = dest_root if dest_root is not None else (root if root.is_dir() else root.parent)
        candidates = _walk(root, excludes) if root.is_dir() else [root]
        for path in candidates:
            if path.suffix.lower() not in allowed:
                result.skipped += 1
                continue
            source_key = str(path.resolve())
            if source_key in seen_sources:
                continue
            seen_sources.add(source_key)
            try:
                file_stat = os.stat(path)
            except OSError as exc:
                result.errors.append(f"{path}: {exc.strerror or exc}")
                continue

            capture_date = read_exif_date(path)
            date_source = "exif"
            if capture_date is None:
                if fallback == "skip":
                    result.no_date += 1
                    continue
                capture_date = datetime.fromtimestamp(file_stat.st_mtime)
                date_source = "mtime"

            folder = base / capture_date.strftime(PATTERNS[pattern])
            filename = (
                f"{capture_date.strftime('%Y%m%d_%H%M%S')}_{path.name}"
                if name_mode == "dated"
                else path.name
            )
            target = _unique_destination(folder / filename, path, used)
            if target.resolve() == path.resolve():
                result.skipped += 1
                continue
            result.plans.append(
                MovePlan(
                    source=path,
                    destination=target,
                    date=capture_date,
                    date_source=date_source,
                )
            )
    return result


def execute_plan(
    plans: Iterable[MovePlan],
    *,
    mode: str = "move",
    on_error: ErrorCallback = None,
) -> List[str]:
    """Apply planned moves or copies; returns error messages."""
    if mode not in ("move", "copy"):
        raise ValueError(f"Invalid mode: {mode!r}")
    errors: List[str] = []
    for plan in plans:
        dest = plan.destination
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() and dest.resolve() != plan.source.resolve():
                counter = 1
                while dest.exists():
                    dest = dest.with_name(f"{dest.stem}_{counter}{dest.suffix}")
                    counter += 1
            if mode == "move":
                shutil.move(str(plan.source), str(dest))
            else:
                shutil.copy2(str(plan.source), str(dest))
        except OSError as exc:
            message = f"{plan.source} -> {dest}: {exc.strerror or exc}"
            errors.append(message)
            if on_error is not None:
                on_error(message)
    return errors

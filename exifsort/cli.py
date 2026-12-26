"""Command-line interface for exifsort."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional, Sequence

from . import __version__
from .organizer import (
    DEFAULT_EXTENSIONS,
    FALLBACKS,
    NAME_MODES,
    PATTERNS,
    build_plan,
    execute_plan,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="exifsort",
        description=(
            "Organize photos and videos into YYYY/MM folders using EXIF capture dates. "
            "Report-only by default; use --move or --copy to apply changes."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  exifsort ~/Pictures\n"
            "  exifsort ~/Pictures --pattern YYYY/MM/DD --move\n"
            "  exifsort ~/Downloads --destination ~/Pictures --copy --name dated -y\n"
        ),
    )
    parser.add_argument("roots", nargs="*", metavar="ROOT", help="Directory or file(s) to organize (default: .)")
    parser.add_argument("--destination", metavar="DIR", help="Target root folder (default: in-place)")
    parser.add_argument(
        "--pattern",
        choices=tuple(PATTERNS),
        default="YYYY/MM",
        help="Folder layout (default: YYYY/MM)",
    )
    parser.add_argument(
        "--fallback",
        choices=FALLBACKS,
        default="mtime",
        help="When EXIF is absent: use file modification time or skip (default: mtime)",
    )
    parser.add_argument(
        "--name",
        choices=NAME_MODES,
        default="original",
        help="Keep original filename or prefix it with the capture timestamp",
    )
    parser.add_argument(
        "--extensions",
        default=",".join(DEFAULT_EXTENSIONS),
        metavar="LIST",
        help="Comma-separated file extensions to consider",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Exclude matching name or path component (repeatable)",
    )
    action_group = parser.add_mutually_exclusive_group()
    action_group.add_argument("--move", action="store_true", help="Move files into date folders")
    action_group.add_argument("--copy", action="store_true", help="Copy files into date folders")
    parser.add_argument("-y", "--yes", action="store_true", help="Skip the confirmation prompt")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON report")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress human-readable report")
    parser.add_argument("-v", "--version", action="version", version=f"exifsort {__version__}")
    return parser


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        value /= 1024
        if value < 1024:
            return f"{value:.1f} {unit}"
    return f"{value:.1f} TiB"


def _print_plan(plan_result, *, mode: str, quiet: bool) -> None:
    if quiet:
        return
    exif_count = sum(1 for p in plan_result.plans if p.date_source == "exif")
    mtime_count = len(plan_result.plans) - exif_count
    label = "DRY RUN" if mode == "report" else mode.upper()
    print(
        f"exifsort: {len(plan_result.plans)} file(s) planned "
        f"({exif_count} EXIF, {mtime_count} mtime) | "
        f"{format_size(plan_result.total_bytes)} | {label}"
    )
    if plan_result.errors:
        print(f"Warning: {len(plan_result.errors)} error(s)", file=sys.stderr)
        for message in plan_result.errors:
            print(f"  ! {message}", file=sys.stderr)
    print()
    for item in plan_result.plans:
        print(f"  {item.source.name:<28} [{item.date_source:<5} {item.date:%Y-%m-%d}] -> {item.destination}")
    if not plan_result.plans:
        print("No files to organize.")
    print()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    roots = args.roots or ["."]
    extensions = tuple(ext.strip() for ext in args.extensions.split(",") if ext.strip())
    if not extensions:
        parser.error("--extensions cannot be empty")

    try:
        plan_result = build_plan(
            roots,
            destination=args.destination,
            pattern=args.pattern,
            fallback=args.fallback,
            name_mode=args.name,
            extensions=extensions,
            excludes=tuple(args.exclude),
        )
    except ValueError as exc:
        parser.error(str(exc))

    mode = "move" if args.move else ("copy" if args.copy else "report")
    quiet = args.quiet or args.json
    _print_plan(plan_result, mode=mode, quiet=quiet)

    action_errors: list[str] = []
    action_status = "dry-run"
    if mode != "report" and plan_result.plans:
        if not args.yes:
            try:
                answer = input(
                    f"\n{mode.upper()} {len(plan_result.plans)} file(s). Continue? [y/N]: "
                )
            except (EOFError, KeyboardInterrupt):
                print("\nCancelled.", file=sys.stderr)
                return 130
            if answer.strip().lower() not in ("y", "yes"):
                print("Cancelled.")
                return 130
        action_errors = execute_plan(plan_result.plans, mode=mode)
        action_status = "completed" if not action_errors else "partial failure"

    if args.json:
        payload = {
            "summary": {
                "planned": len(plan_result.plans),
                "from_exif": sum(1 for p in plan_result.plans if p.date_source == "exif"),
                "from_mtime": sum(1 for p in plan_result.plans if p.date_source == "mtime"),
                "skipped": plan_result.skipped,
                "no_date": plan_result.no_date,
                "total_bytes": plan_result.total_bytes,
                "errors": len(plan_result.errors) + len(action_errors),
            },
            "plans": [
                {
                    "source": str(p.source),
                    "destination": str(p.destination),
                    "date": p.date.isoformat(timespec="seconds"),
                    "date_source": p.date_source,
                }
                for p in plan_result.plans
            ],
            "error_messages": plan_result.errors + action_errors,
            "action": {"mode": mode, "status": action_status},
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif action_errors:
        print("Errors during action:", file=sys.stderr)
        for message in action_errors:
            print(f"  ! {message}", file=sys.stderr)
    elif mode != "report" and not quiet:
        print(f"Action {action_status}: {len(plan_result.plans)} file(s).")

    return 1 if (plan_result.errors or action_errors) else 0


if __name__ == "__main__":
    raise SystemExit(main())

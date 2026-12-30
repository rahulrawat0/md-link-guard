"""Command-line interface for md-link-guard."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import scan

KIND_LABEL = {
    "missing-file": "BROKEN FILE",
    "missing-anchor": "BROKEN ANCHOR",
    "empty-link": "EMPTY LINK",
    "missing-alt": "MISSING ALT",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="md-link-guard",
        description=(
            "Find broken links in your Markdown before your readers do. "
            "Checks relative file links, images and #heading anchors, "
            "fully offline. External URLs are skipped, never fetched."
        ),
    )
    parser.add_argument(
        "paths", nargs="*", default=["."],
        help="Markdown files or folders to scan (default: current folder)",
    )
    parser.add_argument(
        "--root", type=Path, default=None,
        help="folder that root-relative links (/docs/x.md) resolve against "
             "(default: first scanned folder, else current folder)",
    )
    parser.add_argument(
        "--exclude", action="append", default=[], metavar="GLOB",
        help="skip files matching this glob, e.g. 'drafts/*' (repeatable)",
    )
    parser.add_argument(
        "--check-alt", action="store_true",
        help="also flag images with empty alt text: ![](img.png)",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="machine-readable JSON output (for CI scripts)",
    )
    parser.add_argument(
        "--quiet", action="store_true",
        help="only print problems, no summary line",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = [Path(p) for p in args.paths]

    for path in paths:
        if not path.exists():
            print(f"md-link-guard: path does not exist: {path}", file=sys.stderr)
            return 2
    if args.root is not None and not args.root.is_dir():
        print(f"md-link-guard: --root is not a folder: {args.root}", file=sys.stderr)
        return 2

    result = scan(paths, excludes=args.exclude, root=args.root,
                  check_alt=args.check_alt)

    if args.json:
        print(json.dumps({
            "files_checked": result.files_checked,
            "links_checked": result.links_checked,
            "problems": [p.to_dict() for p in result.problems],
            "ok": result.ok,
        }, indent=2))
    else:
        for p in result.problems:
            label = KIND_LABEL.get(p.kind, p.kind.upper())
            print(f"{p.file}:{p.line}: [{label}] {p.target or '(empty)'}"
                  f" — {p.message}")
        if not args.quiet:
            if result.ok:
                print(f"OK: {result.links_checked} link(s) in "
                      f"{result.files_checked} Markdown file(s), none broken.")
            else:
                print(f"\n{len(result.problems)} problem(s) in "
                      f"{result.files_checked} Markdown file(s), "
                      f"{result.links_checked} link(s) checked.")

    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

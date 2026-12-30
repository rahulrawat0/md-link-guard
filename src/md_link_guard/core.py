"""Core logic for md-link-guard: find broken links inside Markdown files.

Everything is offline. External URLs (http, https, mailto, ...) are skipped,
never fetched. Only links that point at files on disk or at headings in a
Markdown file are checked.
"""

from __future__ import annotations

import fnmatch
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdx"}
SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    ".next", ".tox", "dist", "build", ".idea", ".vscode",
}
EXTERNAL_SCHEMES = {
    "http", "https", "ftp", "mailto", "tel", "data", "javascript",
    "ssh", "git", "vscode", "chrome",
}

# [text](target) and ![alt](target), target optionally in <...> and/or with a title.
INLINE_LINK_RE = re.compile(
    r"(!?)\[[^\]]*\]\(\s*(<[^>]*>|[^\s)]+)?(?:\s+[\"'(][^)]*)?\)"
)
# Reference definition: [id]: target "optional title"
REF_DEF_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]+>|\S+)")
# Raw HTML links/images inside Markdown.
HTML_LINK_RE = re.compile(
    r"<(?:a|img)\b[^>]*?\b(?:href|src)\s*=\s*[\"']([^\"']*)[\"']",
    re.IGNORECASE,
)
ATX_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
HTML_ANCHOR_RE = re.compile(r"\b(?:id|name)\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
INLINE_CODE_RE = re.compile(r"`[^`]*`")
FENCE_RE = re.compile(r"^\s*(```+|~~~+)")


@dataclass
class Problem:
    file: Path
    line: int
    target: str
    kind: str  # "missing-file" | "missing-anchor" | "empty-link" | "missing-alt"
    message: str

    def to_dict(self) -> dict:
        return {
            "file": str(self.file),
            "line": self.line,
            "target": self.target,
            "kind": self.kind,
            "message": self.message,
        }


@dataclass
class ScanResult:
    files_checked: int = 0
    links_checked: int = 0
    problems: list[Problem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def slugify_heading(text: str) -> str:
    """GitHub-style heading anchor: lowercase, drop punctuation, spaces -> '-'."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links -> their text
    text = re.sub(r"[`*~]", "", text)  # emphasis/code markers (GitHub keeps "_")
    text = unicodedata.normalize("NFKD", text).strip().lower()
    out = []
    for ch in text:
        if ch.isalnum() or ch in "-_":
            out.append(ch)
        elif ch.isspace():
            out.append("-")
        # every other punctuation character is removed, like GitHub
    return "".join(out)


def collect_anchors(markdown_text: str) -> set[str]:
    """All anchors a Markdown file exposes: heading slugs + HTML id/name."""
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    lines = markdown_text.splitlines()
    in_fence = False
    for i, line in enumerate(lines):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for m in HTML_ANCHOR_RE.finditer(line):
            anchors.add(m.group(1))
        heading = None
        m = ATX_HEADING_RE.match(line)
        if m:
            heading = m.group(2)
        elif (
            line.strip()
            and i + 1 < len(lines)
            and re.match(r"^\s{0,3}(=+|-+)\s*$", lines[i + 1])
            and not line.lstrip().startswith(("#", "-", "*", ">", "|"))
        ):
            heading = line.strip()  # Setext heading
        if heading:
            slug = slugify_heading(heading)
            if not slug:
                continue
            seen = counts.get(slug, 0)
            counts[slug] = seen + 1
            anchors.add(slug if seen == 0 else f"{slug}-{seen}")
    return anchors


def _strip_code(line: str) -> str:
    return INLINE_CODE_RE.sub("", line)


def extract_links(markdown_text: str) -> list[tuple[int, str, bool]]:
    """Return (line_number, raw_target, is_image) for every checkable link."""
    found: list[tuple[int, str, bool]] = []
    in_fence = False
    for lineno, raw_line in enumerate(markdown_text.splitlines(), start=1):
        if FENCE_RE.match(raw_line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = _strip_code(raw_line)
        for m in INLINE_LINK_RE.finditer(line):
            target = (m.group(2) or "").strip()
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            found.append((lineno, target, m.group(1) == "!"))
        ref = REF_DEF_RE.match(line)
        if ref:
            target = ref.group(1).strip()
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            found.append((lineno, target, False))
        for m in HTML_LINK_RE.finditer(line):
            is_image = m.group(0).lower().startswith("<img")
            found.append((lineno, m.group(1).strip(), is_image))
    return found


def is_external(target: str) -> bool:
    if target.startswith("//"):
        return True
    scheme = urlsplit(target).scheme.lower()
    return scheme in EXTERNAL_SCHEMES


def iter_markdown_files(paths: list[Path], excludes: list[str]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_file():
            if path.suffix.lower() in MARKDOWN_SUFFIXES:
                files.append(path)
            continue
        for candidate in sorted(path.rglob("*")):
            if candidate.suffix.lower() not in MARKDOWN_SUFFIXES:
                continue
            if not candidate.is_file() or candidate.is_symlink():
                continue
            rel_parts = candidate.relative_to(path).parts
            if any(part in SKIP_DIRS for part in rel_parts[:-1]):
                continue
            rel = str(candidate.relative_to(path))
            if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(candidate.name, pat)
                   for pat in excludes):
                continue
            files.append(candidate)
    # De-duplicate while keeping order (same file passed twice / overlapping dirs).
    seen: set[Path] = set()
    unique = []
    for f in files:
        key = f.resolve()
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


def check_file(
    md_file: Path,
    root: Path,
    anchor_cache: dict[Path, set[str]],
    check_alt: bool = False,
) -> tuple[int, list[Problem]]:
    """Check one Markdown file. Returns (links_checked, problems)."""
    text = md_file.read_text(encoding="utf-8", errors="replace")
    problems: list[Problem] = []
    checked = 0

    if check_alt:
        in_fence = False
        for lineno, raw_line in enumerate(text.splitlines(), start=1):
            if FENCE_RE.match(raw_line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for m in re.finditer(r"!\[([^\]]*)\]\(([^)]*)\)", _strip_code(raw_line)):
                if not m.group(1).strip():
                    problems.append(Problem(
                        md_file, lineno, m.group(2).strip(), "missing-alt",
                        "image has empty alt text",
                    ))

    for lineno, target, _is_image in extract_links(text):
        if not target:
            problems.append(Problem(
                md_file, lineno, target, "empty-link", "link target is empty",
            ))
            continue
        if is_external(target):
            continue
        checked += 1

        path_part, _, anchor = target.partition("#")
        path_part = unquote(path_part.split("?", 1)[0])
        anchor = unquote(anchor)

        if not path_part:
            dest = md_file  # same-file anchor: [x](#heading)
        elif path_part.startswith("/"):
            dest = root / path_part.lstrip("/")
        else:
            dest = md_file.parent / path_part

        if not dest.exists():
            problems.append(Problem(
                md_file, lineno, target, "missing-file",
                f"linked file does not exist: {path_part}",
            ))
            continue

        if anchor and dest.is_file() and dest.suffix.lower() in MARKDOWN_SUFFIXES:
            key = dest.resolve()
            if key not in anchor_cache:
                anchor_cache[key] = collect_anchors(
                    dest.read_text(encoding="utf-8", errors="replace")
                )
            if anchor not in anchor_cache[key]:
                problems.append(Problem(
                    md_file, lineno, target, "missing-anchor",
                    f"no heading or id matches anchor '#{anchor}' in {dest.name}",
                ))
    return checked, problems


def scan(paths: list[Path], excludes: list[str] | None = None,
         root: Path | None = None, check_alt: bool = False) -> ScanResult:
    excludes = excludes or []
    if root is None:
        root = paths[0] if paths and paths[0].is_dir() else Path.cwd()
    result = ScanResult()
    anchor_cache: dict[Path, set[str]] = {}
    for md_file in iter_markdown_files(paths, excludes):
        result.files_checked += 1
        checked, problems = check_file(md_file, root, anchor_cache, check_alt)
        result.links_checked += checked
        result.problems.extend(problems)
    result.problems.sort(key=lambda p: (str(p.file), p.line))
    return result

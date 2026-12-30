import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from md_link_guard.cli import main
from md_link_guard.core import collect_anchors, extract_links, scan, slugify_heading


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def kinds(result):
    return [p.kind for p in result.problems]


# --- slugify / anchors -------------------------------------------------------

def test_slugify_basic():
    assert slugify_heading("Getting Started!") == "getting-started"
    assert slugify_heading("C++ & Rust: A Guide") == "c--rust-a-guide"
    assert slugify_heading("snake_case stays") == "snake_case-stays"


def test_slugify_link_heading():
    assert slugify_heading("[Install](x.md) now") == "install-now"


def test_collect_anchors_duplicates_and_html():
    text = "# Intro\n\n## Intro\n\n<a id=\"custom\"></a>\n\nSetext Title\n===\n"
    anchors = collect_anchors(text)
    assert {"intro", "intro-1", "custom", "setext-title"} <= anchors


def test_collect_anchors_ignores_fenced_headings():
    assert collect_anchors("```\n# Not A Heading\n```\n") == set()


# --- extraction --------------------------------------------------------------

def test_extract_links_skips_code():
    text = "[real](a.md)\n`[fake](b.md)`\n```\n[fenced](c.md)\n```\n"
    assert extract_links(text) == [(1, "a.md", False)]


def test_extract_reference_and_html_and_image():
    text = "[x][ref]\n\n[ref]: docs/page.md \"Title\"\n\n![alt](img.png)\n<a href=\"other.md\">y</a>\n"
    targets = [t for _, t, _ in extract_links(text)]
    assert targets == ["docs/page.md", "img.png", "other.md"]


def test_extract_angle_bracket_target_with_space():
    assert extract_links("[x](<my file.md>)") == [(1, "my file.md", False)]


# --- scanning ----------------------------------------------------------------

def test_clean_project_passes(tmp_path):
    write(tmp_path / "docs" / "guide.md", "# Guide\n\n## Install Steps\n")
    write(tmp_path / "README.md",
          "# Home\n\n[guide](docs/guide.md#install-steps) [top](#home)\n")
    result = scan([tmp_path])
    assert result.ok and result.files_checked == 2 and result.links_checked == 2


def test_missing_file_and_anchor(tmp_path):
    write(tmp_path / "a.md", "# A\n\n[gone](nope.md) [bad anchor](b.md#nope)\n")
    write(tmp_path / "b.md", "# B\n")
    result = scan([tmp_path])
    assert kinds(result) == ["missing-anchor", "missing-file"] or \
        sorted(kinds(result)) == ["missing-anchor", "missing-file"]
    assert all(p.line == 3 for p in result.problems)


def test_external_links_skipped(tmp_path):
    write(tmp_path / "a.md",
          "[web](https://example.com/x) [mail](mailto:a@b.c) [cdn](//cdn.example.com/x.js)\n")
    result = scan([tmp_path])
    assert result.ok and result.links_checked == 0


def test_empty_link_flagged(tmp_path):
    write(tmp_path / "a.md", "[nothing]()\n")
    assert kinds(scan([tmp_path])) == ["empty-link"]


def test_url_encoded_and_query_paths(tmp_path):
    write(tmp_path / "my file.md", "# Hi\n")
    write(tmp_path / "a.md", "[x](my%20file.md) [y](my%20file.md?raw=1)\n")
    assert scan([tmp_path]).ok


def test_root_relative_link(tmp_path):
    write(tmp_path / "docs" / "deep" / "page.md", "[home](/README.md)\n")
    write(tmp_path / "README.md", "# Home\n")
    assert scan([tmp_path]).ok


def test_node_modules_and_exclude_skipped(tmp_path):
    write(tmp_path / "node_modules" / "pkg" / "README.md", "[x](gone.md)\n")
    write(tmp_path / "drafts" / "wip.md", "[x](gone.md)\n")
    write(tmp_path / "README.md", "# Home\n")
    result = scan([tmp_path], excludes=["drafts/*"])
    assert result.ok and result.files_checked == 1


def test_check_alt(tmp_path):
    write(tmp_path / "img.png", "not really a png")
    write(tmp_path / "a.md", "![](img.png)\n![described](img.png)\n")
    assert scan([tmp_path]).ok
    assert kinds(scan([tmp_path], check_alt=True)) == ["missing-alt"]


def test_same_file_anchor(tmp_path):
    write(tmp_path / "a.md", "# Title\n\n[ok](#title) [bad](#missing)\n")
    assert kinds(scan([tmp_path])) == ["missing-anchor"]


# --- CLI ---------------------------------------------------------------------

def test_cli_exit_codes(tmp_path, capsys):
    write(tmp_path / "a.md", "[x](gone.md)\n")
    assert main([str(tmp_path)]) == 1
    assert "BROKEN FILE" in capsys.readouterr().out
    assert main([str(tmp_path / "does-not-exist")]) == 2
    write(tmp_path / "a.md", "# Fine\n")
    assert main([str(tmp_path)]) == 0


def test_cli_json(tmp_path, capsys):
    write(tmp_path / "a.md", "[x](gone.md)\n")
    assert main(["--json", str(tmp_path)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["problems"][0]["kind"] == "missing-file"
    assert payload["problems"][0]["line"] == 1

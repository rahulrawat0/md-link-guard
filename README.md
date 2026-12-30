# md-link-guard

Your README links to a file you renamed three commits ago. Nobody told you.

`md-link-guard` scans your Markdown files and reports every link that
points at a file that does not exist, or at a `#heading` anchor that is
not there. Fully offline, zero dependencies, Python 3.10+. External URLs
are skipped, never fetched — this tool only checks what is on disk, so it
is fast and safe to run in CI on every push.

## Install

```bash
pip install git+https://github.com/rahulrawat0/md-link-guard
```

Or run it without installing:

```bash
git clone https://github.com/rahulrawat0/md-link-guard
cd md-link-guard
PYTHONPATH=src python -m md_link_guard.cli examples/demo
```

## Use

```bash
md-link-guard                  # scan Markdown in the current folder
md-link-guard docs README.md   # scan specific folders/files
md-link-guard --exclude 'drafts/*' .
md-link-guard --check-alt .    # also flag images with empty alt text
md-link-guard --json .         # machine-readable output for CI
mlg .                          # short alias
```

On the bundled demo project:

```text
$ md-link-guard examples/demo
OK: 4 link(s) in 3 Markdown file(s), none broken.
```

When something is broken, you get the exact file and line:

```text
$ md-link-guard /tmp/mlg-broken
/tmp/mlg-broken/a.md:3: [BROKEN FILE] nope.md — linked file does not exist: nope.md
/tmp/mlg-broken/a.md:3: [BROKEN ANCHOR] #missing — no heading or id matches anchor '#missing' in a.md

2 problem(s) in 1 Markdown file(s), 2 link(s) checked.
```

## What it checks

- Inline links and images: `[text](docs/guide.md)`, `![alt](img.png)`
- Reference-style link definitions: `[ref]: docs/guide.md`
- Raw HTML inside Markdown: `<a href="...">`, `<img src="...">`
- Heading anchors, GitHub-style: `docs/guide.md#install-steps`, `#top`,
  duplicate headings (`#intro`, `#intro-1`), Setext headings, and explicit
  HTML `id`/`name` anchors
- Empty links: `[nothing]()`
- URL-encoded paths (`my%20file.md`), query strings (`file.md?raw=1`),
  angle-bracket targets (`<my file.md>`), and root-relative links
  (`/docs/x.md`, resolved against `--root` or the first scanned folder)

Links inside code fences and inline code are ignored, as they should be.
Folders like `.git`, `node_modules` and `.venv` are skipped automatically.

## What it does not do

- It does **not** check external URLs. `https://...` links are skipped —
  no network calls, ever. Pair it with an online checker if you need that.
- It does not validate anchors in non-Markdown files (PDFs, HTML pages).

## Exit codes (CI-friendly)

| Code | Meaning |
|---|---|
| `0` | No broken links |
| `1` | Broken links found |
| `2` | Bad path or bad `--root` |

```yaml
# GitHub Actions example
- run: pip install git+https://github.com/rahulrawat0/md-link-guard
- run: md-link-guard .
```

## Tests

```bash
pip install pytest
python -m pytest tests -q   # 18 tests
```

## License

MIT — see [LICENSE](LICENSE).

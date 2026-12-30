"""md-link-guard: offline broken-link checker for Markdown files."""

from .core import Problem, ScanResult, collect_anchors, scan, slugify_heading

__version__ = "1.0.0"
__all__ = [
    "Problem", "ScanResult", "collect_anchors", "scan", "slugify_heading",
    "__version__",
]

"""Export the same validated brief to machine and human-readable formats."""

from .json_report import render_json, write_json_report
from .markdown_report import render_markdown, write_markdown_report

__all__ = [
    "render_json",
    "render_markdown",
    "write_json_report",
    "write_markdown_report",
]

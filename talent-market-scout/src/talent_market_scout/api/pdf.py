"""Render stored Markdown market briefs as downloadable PDF documents."""

import re
from collections.abc import Iterable
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

_ACCENT = colors.HexColor("#5368C8")
_INK = colors.HexColor("#25334D")
_MUTED = colors.HexColor("#66738A")
_GRID = colors.HexColor("#DFE4EE")
_HEADER_BG = colors.HexColor("#F0F3FC")


@lru_cache(maxsize=1)
def _fonts() -> tuple[str, str]:
    font_directory = Path(reportlab.__file__).parent / "fonts"
    regular = font_directory / "Vera.ttf"
    bold = font_directory / "VeraBd.ttf"
    italic = font_directory / "VeraIt.ttf"
    bold_italic = font_directory / "VeraBI.ttf"
    if all(path.is_file() for path in (regular, bold, italic, bold_italic)):
        pdfmetrics.registerFont(TTFont("ScoutVera", str(regular)))
        pdfmetrics.registerFont(TTFont("ScoutVera-Bold", str(bold)))
        pdfmetrics.registerFont(TTFont("ScoutVera-Italic", str(italic)))
        pdfmetrics.registerFont(TTFont("ScoutVera-BoldItalic", str(bold_italic)))
        pdfmetrics.registerFontFamily(
            "ScoutVera",
            normal="ScoutVera",
            bold="ScoutVera-Bold",
            italic="ScoutVera-Italic",
            boldItalic="ScoutVera-BoldItalic",
        )
        return "ScoutVera", "ScoutVera-Bold"
    return "Helvetica", "Helvetica-Bold"


def _inline_markup(value: str) -> str:
    escaped = escape(value)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", escaped)
    escaped = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', escaped)
    return escaped


def _table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_table_separator(cells: Iterable[str]) -> bool:
    return all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def _styles() -> tuple[dict[str, ParagraphStyle], str]:
    regular, bold = _fonts()
    styles = {
        "title": ParagraphStyle(
            "ScoutTitle",
            fontName=bold,
            fontSize=19,
            leading=24,
            textColor=_INK,
            spaceAfter=12,
            keepWithNext=True,
        ),
        "heading": ParagraphStyle(
            "ScoutHeading",
            fontName=bold,
            fontSize=13,
            leading=17,
            textColor=colors.HexColor("#304779"),
            spaceBefore=12,
            spaceAfter=6,
            keepWithNext=True,
        ),
        "subheading": ParagraphStyle(
            "ScoutSubheading",
            fontName=bold,
            fontSize=10.5,
            leading=14,
            textColor=colors.HexColor("#40527C"),
            spaceBefore=9,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "ScoutBody",
            fontName=regular,
            fontSize=9.5,
            leading=14,
            textColor=_INK,
            spaceAfter=6,
        ),
        "table_header": ParagraphStyle(
            "ScoutTableHeader",
            fontName=bold,
            fontSize=8.5,
            leading=11,
            textColor=_INK,
        ),
        "table_body": ParagraphStyle(
            "ScoutTableBody",
            fontName=regular,
            fontSize=8.5,
            leading=11,
            textColor=_INK,
        ),
        "eyebrow": ParagraphStyle(
            "ScoutEyebrow",
            fontName=bold,
            fontSize=7.5,
            leading=10,
            textColor=_ACCENT,
            spaceAfter=8,
            alignment=TA_LEFT,
        ),
    }
    return styles, regular


def _paragraph(value: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(_inline_markup(value), style)


def _render_table(
    rows: list[list[str]],
    *,
    available_width: float,
    styles: dict[str, ParagraphStyle],
) -> Table:
    column_count = max(len(row) for row in rows)
    normalized_rows = [
        row + [""] * (column_count - len(row))
        for row in rows
    ]
    data = [
        [
            _paragraph(cell, styles["table_header" if row_index == 0 else "table_body"])
            for cell in row
        ]
        for row_index, row in enumerate(normalized_rows)
    ]
    table = Table(
        data,
        colWidths=[available_width / column_count] * column_count,
        repeatRows=1,
        hAlign="LEFT",
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _HEADER_BG),
                ("GRID", (0, 0), (-1, -1), 0.5, _GRID),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def _story(markdown: str, available_width: float) -> tuple[list[Any], dict[str, ParagraphStyle]]:
    styles, _regular_font = _styles()
    lines = markdown.splitlines()
    story: list[Any] = [
        Paragraph("TALENT MARKET SCOUT · MARKET BRIEF", styles["eyebrow"])
    ]
    index = 0

    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue

        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            level = len(heading.group(1))
            style = styles["title"] if level == 1 else (
                styles["heading"] if level == 2 else styles["subheading"]
            )
            story.append(_paragraph(heading.group(2), style))
            index += 1
            continue

        if line.startswith("|"):
            table_lines: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_lines.append(lines[index].strip())
                index += 1
            rows = [_table_cells(table_line) for table_line in table_lines]
            if len(rows) > 1 and _is_table_separator(rows[1]):
                rows.pop(1)
            if rows:
                story.append(
                    _render_table(
                        rows,
                        available_width=available_width,
                        styles=styles,
                    )
                )
                story.append(Spacer(1, 7))
            continue

        if line.startswith("- ") or re.match(r"^\d+\.\s+", line):
            ordered = bool(re.match(r"^\d+\.\s+", line))
            items: list[ListItem] = []
            while index < len(lines):
                item_line = lines[index].strip()
                item_match = (
                    re.match(r"^\d+\.\s+(.+)$", item_line)
                    if ordered
                    else re.match(r"^-\s+(.+)$", item_line)
                )
                if not item_match:
                    break
                items.append(ListItem(_paragraph(item_match.group(1), styles["body"])))
                index += 1
            story.append(
                ListFlowable(
                    items,
                    bulletType="1" if ordered else "bullet",
                    start="1",
                    leftIndent=16,
                    bulletFontName=styles["body"].fontName,
                    bulletFontSize=8,
                    spaceAfter=5,
                )
            )
            continue

        paragraph_lines = [line]
        index += 1
        while index < len(lines):
            next_line = lines[index].strip()
            if not next_line or next_line.startswith(("#", "-", "|")):
                break
            paragraph_lines.append(next_line)
            index += 1
        story.append(_paragraph(" ".join(paragraph_lines), styles["body"]))

    return story, styles


def render_markdown_pdf(markdown: str, *, title: str = "Talent Market Brief") -> bytes:
    """Render a market brief in Markdown into a portable PDF byte stream."""
    buffer = BytesIO()
    left_margin = 19 * mm
    right_margin = 19 * mm
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=left_margin,
        rightMargin=right_margin,
        topMargin=17 * mm,
        bottomMargin=18 * mm,
        title=title,
        author="Talent Market Scout",
    )
    story, style_map = _story(
        markdown,
        available_width=A4[0] - left_margin - right_margin,
    )
    regular_font = style_map["body"].fontName

    def draw_footer(canvas, _document) -> None:
        canvas.saveState()
        canvas.setStrokeColor(_GRID)
        canvas.setLineWidth(0.5)
        canvas.line(left_margin, 13 * mm, A4[0] - right_margin, 13 * mm)
        canvas.setFont(regular_font, 7.5)
        canvas.setFillColor(_MUTED)
        canvas.drawString(left_margin, 9 * mm, "Talent Market Scout")
        canvas.drawRightString(
            A4[0] - right_margin,
            9 * mm,
            f"Page {canvas.getPageNumber()}",
        )
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()

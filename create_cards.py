"""Generate printable vector QR codes for card clue pages."""

from __future__ import annotations

import ipaddress
import random
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Sequence
from urllib.parse import urlsplit

from reportlab.graphics import renderSVG
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.graphics import renderPDF
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from create_links import Card


DEFAULT_CARD_COLUMNS = 4
CARD_ROWS = 3
PAGE_MARGIN = 5 * mm
CARD_GUTTER = 0 * mm
MONTH_NAMES = (
    "Januari",
    "Februari",
    "Maart",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Augustus",
    "September",
    "Oktober",
    "November",
    "December",
)


def _validate_base_url(base_url: str) -> str:
    try:
        parsed = urlsplit(base_url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise ValueError(f"Invalid base URL: {base_url}") from error

    if (
        parsed.scheme not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Base URL must be an HTTP(S) origin with no path or credentials")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Base URL port must be between 1 and 65535")

    if hostname.lower() == "localhost":
        raise ValueError("Base URL must use the laptop's Wi-Fi address, not localhost")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address and (address.is_loopback or address.is_unspecified):
        raise ValueError("Base URL must use an address reachable from the phone")

    return f"{parsed.scheme}://{parsed.netloc}"


def card_url(base_url: str, card_id: int) -> str:
    """Build the phone-accessible URL for one card."""
    origin = _validate_base_url(base_url)
    if isinstance(card_id, bool) or not isinstance(card_id, int) or card_id < 1:
        raise ValueError("Card id must be a positive integer")
    return f"{origin}/cards/{card_id}"


def create_qr_drawing(url: str) -> Drawing:
    """Create a vector QR drawing with an aligned white background."""
    drawing = createBarcodeDrawing("QR", value=url, barLevel="M")
    drawing.insert(
        0,
        Rect(
            0,
            0,
            drawing.width,
            drawing.height,
            fillColor=colors.white,
            strokeColor=None,
        ),
    )
    return drawing


def generate_qr_codes(
    cards: Sequence[Card], base_url: str, output_dir: str | Path
) -> Dict[int, Path]:
    """Write one SVG QR code per card and return their output paths."""
    if not cards:
        raise ValueError("Cannot generate QR codes: the card list is empty")

    origin = _validate_base_url(base_url)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)

    output_paths: Dict[int, Path] = {}
    for card in cards:
        url = card_url(origin, card.id)
        output_path = destination / f"{card.id}.svg"
        renderSVG.drawToFile(create_qr_drawing(url), str(output_path))
        output_paths[card.id] = output_path
    return output_paths


def _answer_text(card: Card) -> str:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", card.date):
        raise ValueError(f"Card {card.id} date must use YYYY-MM format")
    date = datetime.strptime(card.date, "%Y-%m")
    return f"{MONTH_NAMES[date.month - 1]} {date.year}"


def _wrap_text(text: str, width: float, font_size: float) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current_line = ""

    for word in words:
        if pdfmetrics.stringWidth(word, "Helvetica", font_size) > width:
            if current_line:
                lines.append(current_line)
                current_line = ""
            part = ""
            for character in word:
                if part and pdfmetrics.stringWidth(
                    part + character, "Helvetica", font_size
                ) > width:
                    lines.append(part)
                    part = character
                else:
                    part += character
            current_line = part
            continue

        candidate = f"{current_line} {word}".strip()
        if pdfmetrics.stringWidth(candidate, "Helvetica", font_size) <= width:
            current_line = candidate
        else:
            if current_line:
                lines.append(current_line)
            current_line = word

    if current_line:
        lines.append(current_line)
    return lines


@dataclass(frozen=True)
class _AnswerLayout:
    type_lines: list[str]
    month: str
    year: str
    month_font_size: float
    year_font_size: float
    detail_font_size: float
    clue_lines: list[str]


def _answer_layout(
    card: Card, panel_height: float, text_width: float
) -> _AnswerLayout:
    month, year = _answer_text(card).split()
    month_font_size = text_width / pdfmetrics.stringWidth(
        max(MONTH_NAMES, key=len), "Helvetica-Bold", 1
    )
    year_font_size = text_width / pdfmetrics.stringWidth(
        year, "Helvetica-Bold", 1
    )
    type_text = card.input_type.title()
    available_height = panel_height - 2 * mm

    for font_size in (10, 9, 8, 7, 6):
        type_lines = _wrap_text(type_text, text_width, font_size)
        clue_lines = _wrap_text(card.clue, text_width, font_size)
        detail_leading = font_size * 1.2
        total_height = (
            month_font_size
            + year_font_size
            + (len(type_lines) + len(clue_lines)) * detail_leading
        )
        if total_height <= available_height:
            return _AnswerLayout(
                type_lines=type_lines,
                month=month,
                year=year,
                month_font_size=month_font_size,
                year_font_size=year_font_size,
                detail_font_size=font_size,
                clue_lines=clue_lines,
            )

    raise ValueError(
        f"Card {card.id} has a type/clue too long to fit on the card back; "
        "shorten the clue or use 4 columns."
    )


def _validated_color_palette(
    palette: Sequence[str] | None,
) -> list[colors.Color] | None:
    if palette is None:
        return None
    if not 5 <= len(palette) <= 10:
        raise ValueError("Color palette must contain between 5 and 10 colors")

    validated: list[colors.Color] = []
    for color in palette:
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            raise ValueError(f"Invalid color {color!r}; use a #RRGGBB hex value")
        validated.append(colors.HexColor(color))
    return validated


def _card_color_assignments(
    cards: Sequence[Card], palette: Sequence[colors.Color] | None
) -> Dict[int, colors.Color]:
    if palette is None:
        return {}

    shuffled_palette = list(palette)
    random.Random(8675309).shuffle(shuffled_palette)
    return {
        card.id: shuffled_palette[index % len(shuffled_palette)]
        for index, card in enumerate(sorted(cards, key=lambda card: card.id))
    }


def _contrast_color(fill_color: colors.Color) -> colors.Color:
    luminance = (
        0.2126 * fill_color.red
        + 0.7152 * fill_color.green
        + 0.0722 * fill_color.blue
    )
    return colors.white if luminance < 0.5 else colors.black


def _draw_card(
    pdf_canvas: canvas.Canvas,
    card: Card,
    base_url: str,
    x: float,
    y: float,
    width: float,
    height: float,
    card_color: colors.Color | None = None,
) -> None:
    panel_height = height / 2
    center_x = x + width / 2
    qr_panel_y = y + panel_height
    qr_drawing = create_qr_drawing(card_url(base_url, card.id))
    qr_size = min(panel_height - 5 * mm, width - 10 * mm)
    qr_scale = qr_size / qr_drawing.width

    pdf_canvas.saveState()
    if card_color is not None:
        text_color = _contrast_color(card_color)
        pdf_canvas.setFillColor(card_color)
        pdf_canvas.rect(x, y, width, height, fill=1, stroke=0)
    else:
        text_color = colors.black

    pdf_canvas.setStrokeColor(colors.HexColor("#8b8b8b"))
    pdf_canvas.setLineWidth(0.45)
    pdf_canvas.setDash(2, 2)
    pdf_canvas.rect(x, y, width, height)
    pdf_canvas.setDash(1, 2)
    pdf_canvas.line(x, y + panel_height, x + width, y + panel_height)
    pdf_canvas.setDash()

    pdf_canvas.saveState()
    pdf_canvas.translate(
        center_x - qr_drawing.width * qr_scale / 2,
        qr_panel_y + (panel_height - qr_size) / 2,
    )
    pdf_canvas.scale(qr_scale, qr_scale)
    renderPDF.draw(qr_drawing, pdf_canvas, 0, 0)
    pdf_canvas.restoreState()

    answer_layout = _answer_layout(
        card, panel_height, width - 8 * mm
    )
    detail_leading = answer_layout.detail_font_size * 1.2
    line_layout = [
        *(
            (line, "Helvetica", answer_layout.detail_font_size, detail_leading)
            for line in answer_layout.type_lines
        ),
        (
            answer_layout.month,
            "Helvetica-Bold",
            answer_layout.month_font_size,
            answer_layout.month_font_size,
        ),
        (
            answer_layout.year,
            "Helvetica-Bold",
            answer_layout.year_font_size,
            answer_layout.year_font_size,
        ),
        *(
            (line, "Helvetica", answer_layout.detail_font_size, detail_leading)
            for line in answer_layout.clue_lines
        ),
    ]
    text_height = sum(line[3] for line in line_layout)

    pdf_canvas.saveState()
    pdf_canvas.translate(center_x, y + panel_height / 2)
    pdf_canvas.rotate(180)
    pdf_canvas.setFillColor(text_color)
    line_top = text_height / 2
    for text, font, font_size, leading in line_layout:
        pdf_canvas.setFont(font, font_size)
        baseline = line_top - leading / 2 - font_size * 0.25
        pdf_canvas.drawCentredString(0, baseline, text)
        line_top -= leading
    pdf_canvas.restoreState()
    pdf_canvas.restoreState()


def create_printable_pdf(
    cards: Sequence[Card],
    base_url: str,
    output_path: str | Path,
    columns: int = DEFAULT_CARD_COLUMNS,
    color_palette: Sequence[str] | None = None,
) -> int:
    """Create an A4 fold-over card PDF and return its page count."""
    if not cards:
        raise ValueError("Cannot create a PDF: the card list is empty")
    if columns not in {3, 4}:
        raise ValueError("Card columns must be either 3 or 4")
    validated_palette = _validated_color_palette(color_palette)
    card_colors = _card_color_assignments(cards, validated_palette)

    origin = _validate_base_url(base_url)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    page_width, page_height = A4
    card_width = (
        page_width - 2 * PAGE_MARGIN - (columns - 1) * CARD_GUTTER
    ) / columns
    card_height = (
        page_height - 2 * PAGE_MARGIN - (CARD_ROWS - 1) * CARD_GUTTER
    ) / CARD_ROWS
    panel_height = card_height / 2
    for card in cards:
        _answer_layout(card, panel_height, card_width - 8 * mm)

    pdf_canvas = canvas.Canvas(str(destination), pagesize=A4)
    pdf_canvas.setTitle("Friend Group Game Cards")
    cards_per_page = columns * CARD_ROWS
    page_count = (len(cards) + cards_per_page - 1) // cards_per_page

    for page_index in range(page_count):
        page_cards = cards[
            page_index * cards_per_page : (page_index + 1) * cards_per_page
        ]
        for slot, card in enumerate(page_cards):
            row, column = divmod(slot, columns)
            x = PAGE_MARGIN + column * (card_width + CARD_GUTTER)
            y = (
                page_height
                - PAGE_MARGIN
                - (row + 1) * card_height
                - row * CARD_GUTTER
            )
            _draw_card(
                pdf_canvas,
                card,
                origin,
                x,
                y,
                card_width,
                card_height,
                card_colors.get(card.id),
            )
        if page_index < page_count - 1:
            pdf_canvas.showPage()

    pdf_canvas.save()
    return page_count
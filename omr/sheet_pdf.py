"""Printable answer sheets: four ArUco corner markers, a QR code and the bubble grid."""
from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from . import layout as L

QR_PREFIX = "SG1:"
ARUCO_DICT = cv2.aruco.DICT_4X4_50


@dataclass(frozen=True)
class SheetSpec:
    code: str
    quiz_title: str
    course_name: str
    student_name: str
    variant_label: str
    num_questions: int
    num_options: int


def qr_payload(code: str) -> str:
    return f"{QR_PREFIX}{code}"


def parse_qr_payload(text: str | None) -> str | None:
    if text and text.startswith(QR_PREFIX) and len(text) > len(QR_PREFIX):
        return text[len(QR_PREFIX):].strip()
    return None


_FOLD = str.maketrans({"ș": "s", "ş": "s", "Ș": "S", "Ş": "S", "ț": "t", "ţ": "t", "Ț": "T", "Ţ": "T"})


def pdf_text(text: str) -> str:
    """The standard PDF fonts have no ș/ț; fold Romanian diacritics so names stay readable."""
    folded = unicodedata.normalize("NFKD", text.translate(_FOLD))
    return "".join(c for c in folded if not unicodedata.combining(c))


@lru_cache(maxsize=None)
def marker_bits(marker_id: int) -> np.ndarray:
    """The marker as a MARKER_CELLS x MARKER_CELLS array, 0 = black cell."""
    dictionary = cv2.aruco.getPredefinedDictionary(ARUCO_DICT)
    return cv2.aruco.generateImageMarker(dictionary, marker_id, L.MARKER_CELLS, borderBits=1)


def _y(y_mm: float) -> float:
    """Layout y (from the top) to PDF y (from the bottom), in points."""
    return (L.PAGE_H_MM - y_mm) * mm


def _draw_marker(c: canvas.Canvas, marker_id: int) -> None:
    x0, y0 = L.marker_origin(marker_id)
    cell = L.MARKER_SIZE_MM / L.MARKER_CELLS
    bits = marker_bits(marker_id)
    c.setFillColorRGB(0, 0, 0)
    for r in range(L.MARKER_CELLS):
        for col in range(L.MARKER_CELLS):
            if bits[r, col] == 0:
                c.rect((x0 + col * cell) * mm, _y(y0 + (r + 1) * cell), cell * mm, cell * mm, stroke=0, fill=1)


def _draw_qr(c: canvas.Canvas, payload: str) -> None:
    widget = QrCodeWidget(payload, barLevel="M", barBorder=2)
    x0, y0, x1, y1 = widget.getBounds()
    size = L.QR_SIZE_MM * mm
    drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    drawing.add(widget)
    renderPDF.draw(drawing, c, L.QR_X_MM * mm, _y(L.QR_Y_MM + L.QR_SIZE_MM))


def _draw_page(c: canvas.Canvas, spec: SheetSpec) -> None:
    for marker_id in L.MARKER_IDS:
        _draw_marker(c, marker_id)
    _draw_qr(c, qr_payload(spec.code))

    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(20 * mm, _y(36), pdf_text(spec.quiz_title)[:60])
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, _y(43), pdf_text(spec.course_name)[:80])
    c.setFont("Helvetica", 11)
    c.drawString(20 * mm, _y(53), f"Student: {pdf_text(spec.student_name)}"[:70])
    c.drawString(20 * mm, _y(60), f"Varianta: {pdf_text(spec.variant_label)}")
    c.setFont("Helvetica", 8)
    c.drawString(20 * mm, _y(68), "Umpleti complet o singura bula pe intrebare, cu pix sau carioca inchisa la culoare.")
    c.drawString(20 * mm, _y(72), "Nu indoiti foaia si nu scrieti peste patratele din colturi sau peste codul QR.")
    c.drawString(L.QR_X_MM * mm, _y(L.QR_Y_MM + L.QR_SIZE_MM + 4), f"cod {spec.code}")

    grid = L.bubble_layout(spec.num_questions, spec.num_options)
    columns = (spec.num_questions - 1) // L.ROWS_PER_COLUMN + 1
    c.setFont("Helvetica-Bold", 8)
    for column in range(columns):
        x0 = L.column_left(column, spec.num_options) + L.LABEL_WIDTH_MM
        for o in range(spec.num_options):
            cx = x0 + o * L.OPTION_PITCH_MM + L.OPTION_PITCH_MM / 2
            c.drawCentredString(cx * mm, _y(L.GRID_TOP_MM - 5.5), L.OPTION_LETTERS[o])

    c.setLineWidth(0.7)
    c.setStrokeColorRGB(0, 0, 0)
    for row in grid:
        first = row[0]
        c.setFont("Helvetica", 8)
        c.drawRightString((first.x - L.OPTION_PITCH_MM / 2 - 1.5) * mm, _y(first.y + 1.1), f"{first.question + 1}.")
        for bubble in row:
            c.circle(bubble.x * mm, _y(bubble.y), L.BUBBLE_RADIUS_MM * mm, stroke=1, fill=0)


def render_sheets(specs: list[SheetSpec]) -> bytes:
    """One A4 page per sheet, in the order given."""
    if not specs:
        raise ValueError("no sheets to render")
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(L.PAGE_W_MM * mm, L.PAGE_H_MM * mm))
    c.setTitle("SnapGrade")
    for spec in specs:
        L.validate_shape(spec.num_questions, spec.num_options)
        _draw_page(c, spec)
        c.showPage()
    c.save()
    return buf.getvalue()

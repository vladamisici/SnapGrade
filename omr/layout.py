"""Geometry of a SnapGrade answer sheet, in millimetres from the page's top-left corner.

The sheet generator and the reader both import this module, so the two can never
disagree about where a marker, the QR code or a bubble is.
"""
from __future__ import annotations

from dataclasses import dataclass

PAGE_W_MM = 210.0
PAGE_H_MM = 297.0

# Four ArUco markers, one per corner. Their ids tell the reader which corner is which,
# so a sheet scanned upside down or rotated is registered the same way.
MARKER_SIZE_MM = 15.0
MARKER_MARGIN_MM = 10.0
MARKER_IDS = (0, 1, 2, 3)  # top-left, top-right, bottom-right, bottom-left
MARKER_CELLS = 6  # 4x4 data bits plus a one-cell black border

QR_X_MM, QR_Y_MM, QR_SIZE_MM = 158.0, 30.0, 32.0

GRID_LEFT_MM = 20.0
GRID_TOP_MM = 86.0
ROW_PITCH_MM = 7.2
OPTION_PITCH_MM = 6.5
BUBBLE_RADIUS_MM = 2.4
LABEL_WIDTH_MM = 9.0
COLUMN_GAP_MM = 8.0
ROWS_PER_COLUMN = 25
MAX_COLUMNS = 3

MAX_QUESTIONS = ROWS_PER_COLUMN * MAX_COLUMNS
MIN_OPTIONS, MAX_OPTIONS = 2, 6
OPTION_LETTERS = "ABCDEF"


@dataclass(frozen=True)
class Bubble:
    question: int
    option: int
    x: float  # centre, mm
    y: float  # centre, mm


def marker_origin(marker_id: int) -> tuple[float, float]:
    """Top-left corner of a marker, in mm."""
    far_x = PAGE_W_MM - MARKER_MARGIN_MM - MARKER_SIZE_MM
    far_y = PAGE_H_MM - MARKER_MARGIN_MM - MARKER_SIZE_MM
    return {
        0: (MARKER_MARGIN_MM, MARKER_MARGIN_MM),
        1: (far_x, MARKER_MARGIN_MM),
        2: (far_x, far_y),
        3: (MARKER_MARGIN_MM, far_y),
    }[marker_id]


def marker_corners_mm(marker_id: int) -> list[tuple[float, float]]:
    """The marker's corners in the order ArUco reports them: TL, TR, BR, BL."""
    x, y = marker_origin(marker_id)
    s = MARKER_SIZE_MM
    return [(x, y), (x + s, y), (x + s, y + s), (x, y + s)]


def validate_shape(num_questions: int, num_options: int) -> None:
    if not 1 <= num_questions <= MAX_QUESTIONS:
        raise ValueError(f"num_questions must be between 1 and {MAX_QUESTIONS}")
    if not MIN_OPTIONS <= num_options <= MAX_OPTIONS:
        raise ValueError(f"num_options must be between {MIN_OPTIONS} and {MAX_OPTIONS}")


def column_width(num_options: int) -> float:
    return LABEL_WIDTH_MM + num_options * OPTION_PITCH_MM


def column_left(column: int, num_options: int) -> float:
    return GRID_LEFT_MM + column * (column_width(num_options) + COLUMN_GAP_MM)


def bubble_layout(num_questions: int, num_options: int) -> list[list[Bubble]]:
    """Bubble centres, indexed [question][option]."""
    validate_shape(num_questions, num_options)
    rows: list[list[Bubble]] = []
    for q in range(num_questions):
        column, row = divmod(q, ROWS_PER_COLUMN)
        x0 = column_left(column, num_options) + LABEL_WIDTH_MM
        y = GRID_TOP_MM + row * ROW_PITCH_MM
        rows.append([
            Bubble(q, o, x0 + o * OPTION_PITCH_MM + OPTION_PITCH_MM / 2, y)
            for o in range(num_options)
        ])
    return rows


def question_box(num_questions: int, num_options: int, question: int) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) in mm around one question's row, label included, for review crops."""
    validate_shape(num_questions, num_options)
    column, row = divmod(question, ROWS_PER_COLUMN)
    x0 = column_left(column, num_options) - 1.0
    y = GRID_TOP_MM + row * ROW_PITCH_MM
    return (x0, y - ROW_PITCH_MM / 2, x0 + column_width(num_options) + 2.0, y + ROW_PITCH_MM / 2)

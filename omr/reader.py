"""Read a scanned answer sheet.

1. register(): find the ArUco corner markers and warp the scan onto the sheet's canonical
   geometry with a homography fitted on every marker corner (RANSAC). Three markers are
   enough, so a thumb over one corner does not lose the sheet. Then decode the QR code.
2. score(): normalise the illumination, measure how dark the inside of each bubble is,
   and decide per question with a threshold learnt from that sheet, not a fixed one.
   Every decision carries a confidence; doubtful ones are flagged for a human.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Iterator

import cv2
import numpy as np
import pymupdf

from . import layout as L
from .sheet_pdf import ARUCO_DICT, parse_qr_payload

try:  # pyzbar needs the zbar system library; OpenCV's decoder is the fallback.
    from pyzbar import pyzbar as _pyzbar
except Exception:  # pragma: no cover - depends on the machine
    _pyzbar = None

PX_PER_MM = 6.0
CANON_W = round(L.PAGE_W_MM * PX_PER_MM)
CANON_H = round(L.PAGE_H_MM * PX_PER_MM)
SCAN_DPI = 200

MIN_MARKERS = 3
BLANK_SHEET_MAX_FILL = 0.25   # no bubble darker than this: nothing was marked
THRESHOLD_MIN, THRESHOLD_MAX = 0.18, 0.6
MIN_SPREAD = 0.08             # floor for the distances confidence is measured against
SEARCH_MM = 0.8               # how far a bubble may sit from its nominal place
INNER_RADIUS = 0.6            # share of the bubble radius that is measured; skips the ring


class RejectedPage(Exception):
    """The page cannot be graded safely. The message says why, in Romanian, for the teacher."""


@dataclass
class Registered:
    image: np.ndarray            # canonical greyscale sheet, CANON_H x CANON_W
    markers_found: int
    code: str | None             # sheet code from the QR, None if unreadable


@dataclass
class QuestionReading:
    question: int
    fills: list[float]
    status: str                  # "ok" | "blank" | "multiple"
    answer: int | None
    confidence: float
    needs_review: bool


@dataclass
class SheetReading:
    threshold: float
    questions: list[QuestionReading] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"threshold": self.threshold, "questions": [asdict(q) for q in self.questions]}


def pdf_pages(source: bytes | str, dpi: int = SCAN_DPI) -> Iterator[np.ndarray]:
    """Rasterise every page of a PDF to greyscale."""
    doc = pymupdf.open(stream=source, filetype="pdf") if isinstance(source, bytes) else pymupdf.open(source)
    with doc:
        for page in doc:
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)
            yield arr[:, : pix.width].copy()


@lru_cache(maxsize=1)
def _aruco_detector() -> cv2.aruco.ArucoDetector:
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    return cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(ARUCO_DICT), params)


def _to_px(points_mm) -> np.ndarray:
    return np.asarray(points_mm, dtype=np.float32) * PX_PER_MM


def register(gray: np.ndarray) -> Registered:
    corners, ids, _ = _aruco_detector().detectMarkers(gray)
    found: dict[int, np.ndarray] = {}
    if ids is not None:
        for quad, marker_id in zip(corners, ids.flatten().tolist()):
            if marker_id in L.MARKER_IDS and marker_id not in found:
                found[marker_id] = quad.reshape(4, 2)
    if len(found) < MIN_MARKERS:
        raise RejectedPage(f"repere lipsă: {len(found)} din 4 detectate")

    src = np.concatenate([found[i] for i in sorted(found)]).astype(np.float32)
    dst = np.concatenate([_to_px(L.marker_corners_mm(i)) for i in sorted(found)])
    homography, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
    if homography is None or int(inliers.sum()) < 4 * MIN_MARKERS - 2:
        raise RejectedPage("repere inconsistente: foaia nu poate fi aliniată")

    canon = cv2.warpPerspective(gray, homography, (CANON_W, CANON_H), flags=cv2.INTER_LINEAR, borderValue=255)
    return Registered(image=canon, markers_found=len(found), code=decode_qr(canon))


def _decode_one(img: np.ndarray) -> str | None:
    if _pyzbar is not None:
        for symbol in _pyzbar.decode(img):
            text = symbol.data.decode("utf-8", "replace")
            if parse_qr_payload(text):
                return text
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    return text or None


def decode_qr(canon: np.ndarray) -> str | None:
    """Sheet code from the QR box; tries the crop first, then a sharper and a wider view."""
    pad = 5.0
    x0, y0 = int((L.QR_X_MM - pad) * PX_PER_MM), int((L.QR_Y_MM - pad) * PX_PER_MM)
    x1 = int((L.QR_X_MM + L.QR_SIZE_MM + pad) * PX_PER_MM)
    y1 = int((L.QR_Y_MM + L.QR_SIZE_MM + pad) * PX_PER_MM)
    crop = canon[max(y0, 0):y1, max(x0, 0):x1]
    big = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    _, binary = cv2.threshold(big, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    for candidate in (crop, big, binary, canon):
        code = parse_qr_payload(_decode_one(candidate))
        if code:
            return code
    return None


def darkness_map(canon: np.ndarray) -> np.ndarray:
    """0 = paper, 1 = black, relative to the local paper brightness.

    The paper level is a max filter wide enough to erase a filled bubble, then smoothed.
    Dividing by it removes shadows and lighting gradients before anything is thresholded.
    """
    g = canon.astype(np.float32)
    k = int(round(2 * L.BUBBLE_RADIUS_MM * PX_PER_MM * 1.6)) | 1
    paper = cv2.dilate(g, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    paper = cv2.GaussianBlur(paper, (0, 0), sigmaX=k / 2)
    return np.clip(1.0 - g / np.maximum(paper, 1.0), 0.0, 1.0)


def _disk_kernel(radius: float) -> np.ndarray:
    r = int(np.ceil(radius))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    k = (xx * xx + yy * yy <= radius * radius).astype(np.float32)
    return k / k.sum()


def _ring_kernel(radius: float, width: float) -> np.ndarray:
    r = int(np.ceil(radius + width))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    d = np.sqrt(xx * xx + yy * yy)
    k = (np.abs(d - radius) <= width / 2).astype(np.float32)
    return k / k.sum()


def measure_fills(canon: np.ndarray, num_questions: int, num_options: int) -> np.ndarray:
    """Mean darkness inside each bubble, [question, option].

    Each bubble is first re-centred on its printed ring within SEARCH_MM, so paper that is
    slightly curved or a scan that is slightly off does not shift the measured disk.
    """
    dark = darkness_map(canon)
    radius_px = L.BUBBLE_RADIUS_MM * PX_PER_MM
    ring = cv2.filter2D(dark, -1, _ring_kernel(radius_px, 2.0), borderType=cv2.BORDER_CONSTANT)
    disk = cv2.filter2D(dark, -1, _disk_kernel(radius_px * INNER_RADIUS), borderType=cv2.BORDER_CONSTANT)
    s = int(round(SEARCH_MM * PX_PER_MM))

    fills = np.zeros((num_questions, num_options), dtype=np.float32)
    for row in L.bubble_layout(num_questions, num_options):
        for b in row:
            cx, cy = int(round(b.x * PX_PER_MM)), int(round(b.y * PX_PER_MM))
            window = ring[cy - s:cy + s + 1, cx - s:cx + s + 1]
            dy, dx = np.unravel_index(int(np.argmax(window)), window.shape)
            fills[b.question, b.option] = disk[cy - s + dy, cx - s + dx]
    return fills


def sheet_clusters(fills: np.ndarray) -> tuple[float, float, float]:
    """(threshold, empty level, marked level) learnt from this sheet alone.

    Two-means (isodata): the cut sits halfway between the mean of the marked bubbles and
    the mean of the empty ones, iterated until it stops moving. A faint pencil sheet and a
    heavy marker sheet each get the cut between their own two populations.
    """
    values = fills.ravel().astype(np.float64)
    t = (values.min() + values.max()) / 2
    for _ in range(50):
        low, high = values[values < t], values[values >= t]
        if not len(low) or not len(high):
            break
        new_t = (low.mean() + high.mean()) / 2
        if abs(new_t - t) < 1e-4:
            t = new_t
            break
        t = new_t
    t = float(np.clip(t, THRESHOLD_MIN, THRESHOLD_MAX))
    low, high = values[values < t], values[values >= t]
    empty = float(low.mean()) if len(low) else 0.0
    marked = float(high.mean()) if len(high) else 1.0
    return t, empty, marked


def sheet_threshold(fills: np.ndarray) -> float:
    return sheet_clusters(fills)[0]


def decide(fills: np.ndarray, review_threshold: float = 0.5) -> SheetReading:
    """Per question: the marked option, or blank, or multiple, with a confidence in 0..1.

    Confidence is how far the decision is from the threshold, measured as a share of the
    distance to this sheet's own marked level (for a mark) or empty level (for the rest):
    1 means "looks exactly like the other marks / empty bubbles on this sheet". A faint
    second mark (an erasure) or a mark barely over the cut scores low and goes to review.
    """
    if float(fills.max()) < BLANK_SHEET_MAX_FILL:
        raise RejectedPage("foaie goală: nicio bulă completată")
    t, empty, marked_level = sheet_clusters(fills)
    up = max(marked_level - t, MIN_SPREAD)
    down = max(t - empty, MIN_SPREAD)
    reading = SheetReading(threshold=round(t, 4))
    for q, row in enumerate(fills.tolist()):
        order = sorted(range(len(row)), key=lambda o: row[o], reverse=True)
        top = row[order[0]]
        second = row[order[1]] if len(order) > 1 else 0.0
        marked = [o for o in range(len(row)) if row[o] >= t]
        if len(marked) == 1:
            status, answer = "ok", marked[0]
            confidence = min((top - t) / up, (t - second) / down)
        elif not marked:
            status, answer = "blank", None
            confidence = (t - top) / down
        else:
            status, answer = "multiple", None
            confidence = 0.0
        confidence = float(np.clip(confidence, 0.0, 1.0))
        reading.questions.append(QuestionReading(
            question=q,
            fills=[round(float(v), 4) for v in row],
            status=status,
            answer=answer,
            confidence=round(confidence, 3),
            needs_review=status == "multiple" or confidence < review_threshold,
        ))
    return reading


def score(canon: np.ndarray, num_questions: int, num_options: int, review_threshold: float = 0.5) -> SheetReading:
    return decide(measure_fills(canon, num_questions, num_options), review_threshold)


def crop_question(canon: np.ndarray, num_questions: int, num_options: int, question: int) -> np.ndarray:
    x0, y0, x1, y1 = (int(round(v * PX_PER_MM)) for v in L.question_box(num_questions, num_options, question))
    return canon[max(y0, 0):y1, max(x0, 0):x1]

"""Synthetic answer sheets with known ground truth, filled and degraded the way real ones are.

Each scenario prints N sheets, fills them with a controlled mix of mark styles (full, pencil,
partial, dot, tick, cross, ring, scribble, erasure, double marks, blanks), degrades them like a
scanner or a phone camera would, and produces a PDF exactly like the one a teacher uploads.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import cv2
import numpy as np
import pymupdf

from omr import layout as L
from omr.sheet_pdf import SheetSpec, render_sheets

# Mark kinds a student actually produces. The benchmark reports results per kind.
CLEAR = ("full", "pencil", "partial", "scribble")
SLOPPY = ("dot", "check", "cross", "ring")


@dataclass
class Truth:
    """What the student meant on one question."""
    kind: str                      # a mark kind, "blank", "double" or "erased"
    options: tuple[int, ...]       # intended options (empty for blank, two for double)


@dataclass
class Scenario:
    name: str
    description: str
    sheets: int = 20
    questions: int = 40
    options: int = 5
    dpi: int = 200                 # scanner resolution of the simulated device
    # Mark mix: kind -> weight. "blank", "double" and "erased" are allowed besides mark kinds.
    mix: dict[str, float] = field(default_factory=lambda: {"full": 1.0})
    ink: tuple[int, int] = (20, 60)        # grey level of the mark
    pencil_ink: tuple[int, int] = (110, 160)
    # Share of sheets filled entirely in pencil (a student keeps one instrument for a sheet).
    pencil_sheets: float = 0.0
    angle: float = 0.0             # max rotation, degrees (random sign)
    perspective: float = 0.0       # phone photo: max corner shift, share of page size
    shadow: float = 0.0            # lighting gradient strength
    vignette: float = 0.0
    paper: int = 255               # 200 ~ grey photocopy paper
    contrast: float = 1.0          # < 1 washes the page out (photocopy)
    noise: float = 0.0
    blur: float = 0.0
    motion_blur: int = 0           # kernel length in px
    jpeg: int | None = None        # JPEG quality the device saves with
    specks: int = 0                # dust specks per page
    fold: bool = False             # a dark fold line across the page
    cover_markers: int = 0         # how many corner markers a thumb covers
    seed: int = 0


def _mm2px(v: float, dpi: int) -> float:
    return v * dpi / 25.4


def _pick(mix: dict[str, float], rng: random.Random) -> str:
    kinds, weights = zip(*mix.items())
    return rng.choices(kinds, weights=weights)[0]


def _draw_mark(img: np.ndarray, kind: str, cx: float, cy: float, r: float, ink: int, rng: random.Random) -> None:
    """Draw one mark centred near (cx, cy), bubble radius r, all in px."""
    jit = 0.12 * r
    cx += rng.uniform(-jit, jit)
    cy += rng.uniform(-jit, jit)
    c = (int(round(cx)), int(round(cy)))
    aa = cv2.LINE_AA
    if kind in ("full", "pencil"):
        cv2.circle(img, c, int(round(r * rng.uniform(0.82, 1.0))), ink, -1, aa)
    elif kind == "partial":  # about half to three quarters of the bubble filled
        a = rng.uniform(0, 2 * math.pi)
        off = r * rng.uniform(0.2, 0.35)
        cv2.circle(img, (int(cx + off * math.cos(a)), int(cy + off * math.sin(a))), int(r * 0.7), ink, -1, aa)
    elif kind == "dot":
        cv2.circle(img, c, max(2, int(r * rng.uniform(0.3, 0.45))), ink, -1, aa)
    elif kind == "check":
        t = max(2, int(r * 0.25))
        pts = np.array([[cx - 0.65 * r, cy], [cx - 0.15 * r, cy + 0.55 * r], [cx + 0.75 * r, cy - 0.7 * r]], np.int32)
        cv2.polylines(img, [pts], False, ink, t, aa)
    elif kind == "cross":
        t = max(2, int(r * 0.22))
        d = 0.75 * r
        cv2.line(img, (int(cx - d), int(cy - d)), (int(cx + d), int(cy + d)), ink, t, aa)
        cv2.line(img, (int(cx - d), int(cy + d)), (int(cx + d), int(cy - d)), ink, t, aa)
    elif kind == "ring":  # circling the bubble instead of filling it
        cv2.ellipse(img, c, (int(r * 1.35), int(r * 1.2)), rng.uniform(0, 180), 0, 340, ink, max(2, int(r * 0.15)), aa)
    elif kind == "scribble":
        prev = c
        for _ in range(rng.randint(8, 14)):
            a = rng.uniform(0, 2 * math.pi)
            d = r * rng.uniform(0.2, 0.85)
            nxt = (int(cx + d * math.cos(a)), int(cy + d * math.sin(a)))
            cv2.line(img, prev, nxt, ink, max(2, int(r * 0.3)), aa)
            prev = nxt
    elif kind == "erased":  # graphite left behind by an eraser
        cv2.circle(img, c, int(r * 0.9), int(rng.uniform(175, 205)), -1, aa)
    else:
        raise ValueError(kind)


def fill_sheet(page: np.ndarray, sc: Scenario, rng: random.Random) -> tuple[np.ndarray, list[Truth]]:
    img = page.copy()
    grid = L.bubble_layout(sc.questions, sc.options)
    r = _mm2px(L.BUBBLE_RADIUS_MM, sc.dpi)
    truths = []
    pencil_sheet = rng.random() < sc.pencil_sheets
    for q in range(sc.questions):
        kind = _pick(sc.mix, rng)
        if pencil_sheet and kind == "full":
            kind = "pencil"
        pen = rng.randint(*(sc.pencil_ink if pencil_sheet else sc.ink))
        if kind == "blank":
            truths.append(Truth("blank", ()))
            continue
        target = rng.randrange(sc.options)
        if kind == "double":
            other = rng.choice([o for o in range(sc.options) if o != target])
            for o in (target, other):
                b = grid[q][o]
                _draw_mark(img, "full", _mm2px(b.x, sc.dpi), _mm2px(b.y, sc.dpi), r, pen, rng)
            truths.append(Truth("double", tuple(sorted((target, other)))))
            continue
        if kind == "erased":  # first answer rubbed out, then the final one filled in
            other = rng.choice([o for o in range(sc.options) if o != target])
            b = grid[q][other]
            _draw_mark(img, "erased", _mm2px(b.x, sc.dpi), _mm2px(b.y, sc.dpi), r, 0, rng)
            mark_kind = "full"
        else:
            mark_kind = kind
        ink = rng.randint(*sc.pencil_ink) if mark_kind == "pencil" else pen
        b = grid[q][target]
        _draw_mark(img, mark_kind, _mm2px(b.x, sc.dpi), _mm2px(b.y, sc.dpi), r, ink, rng)
        truths.append(Truth(kind, (target,)))
    return img, truths


def degrade(img: np.ndarray, sc: Scenario, rng: random.Random, nrng: np.random.Generator) -> np.ndarray:
    out = img.astype(np.float32)
    h, w = out.shape
    if sc.paper < 255 or sc.contrast != 1.0:  # photocopy: grey paper, washed-out ink
        out = sc.paper - (255.0 - out) * sc.contrast * sc.paper / 255.0
    if sc.cover_markers:
        for mid in rng.sample(list(L.MARKER_IDS), sc.cover_markers):
            x, y = L.marker_origin(mid)
            s = L.MARKER_SIZE_MM
            y0, y1 = int(_mm2px(y - 2, sc.dpi)), int(_mm2px(y + s + 2, sc.dpi))
            x0, x1 = int(_mm2px(x - 2, sc.dpi)), int(_mm2px(x + s + 2, sc.dpi))
            out[max(y0, 0):y1, max(x0, 0):x1] = rng.uniform(170, 215)  # skin-toned thumb
    if sc.fold:
        y = int(h * rng.uniform(0.35, 0.65))
        cv2.line(out, (0, y), (w, y + int(rng.uniform(-30, 30))), 150, max(1, int(sc.dpi / 100)), cv2.LINE_AA)
    for _ in range(sc.specks):
        cv2.circle(out, (rng.randrange(w), rng.randrange(h)), rng.randint(1, max(1, int(sc.dpi / 80))),
                   rng.uniform(40, 120), -1)
    if sc.shadow:
        gx = np.linspace(0, 1, w, dtype=np.float32)[None, :]
        gy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        a, b = rng.uniform(-1, 1), rng.uniform(-1, 1)
        ramp = 1.0 - sc.shadow * np.clip(0.5 + 0.5 * (a * (gx - 0.5) * 2 + b * (gy - 0.5) * 2), 0, 1)
        out *= ramp
    if sc.vignette:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
        out *= 1.0 - sc.vignette * np.clip(d - 0.4, 0, 1)
    if sc.angle:
        m = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-sc.angle, sc.angle), 1.0)
        out = cv2.warpAffine(out, m, (w, h), borderValue=255)
    if sc.perspective:  # phone photo: the page sits on a desk, seen at an angle
        pad = int(0.08 * max(w, h))
        cw, ch = w + 2 * pad, h + 2 * pad
        p = sc.perspective
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        dst = np.float32([[pad + rng.uniform(-p, p) * w, pad + rng.uniform(-p, p) * h] if i == 0 else
                          [pad + w + rng.uniform(-p, p) * w, pad + rng.uniform(-p, p) * h] if i == 1 else
                          [pad + w + rng.uniform(-p, p) * w, pad + h + rng.uniform(-p, p) * h] if i == 2 else
                          [pad + rng.uniform(-p, p) * w, pad + h + rng.uniform(-p, p) * h] for i in range(4)])
        hm = cv2.getPerspectiveTransform(src, dst)
        desk = rng.uniform(60, 120)
        out = cv2.warpPerspective(out, hm, (cw, ch), borderValue=desk)
    if sc.motion_blur:
        k = np.zeros((sc.motion_blur, sc.motion_blur), np.float32)
        k[sc.motion_blur // 2, :] = 1.0 / sc.motion_blur
        m = cv2.getRotationMatrix2D((sc.motion_blur / 2 - 0.5, sc.motion_blur / 2 - 0.5), rng.uniform(0, 180), 1)
        out = cv2.filter2D(out, -1, cv2.warpAffine(k, m, k.shape))
    if sc.blur:
        out = cv2.GaussianBlur(out, (0, 0), sc.blur)
    if sc.noise:
        out += nrng.normal(0, sc.noise, out.shape).astype(np.float32)
    return np.clip(out, 0, 255).astype(np.uint8)


def to_pdf(images: list[np.ndarray], dpi: int, jpeg: int | None) -> bytes:
    """Wrap the page images in a PDF the way a scanner or a scanning app does."""
    doc = pymupdf.open()
    for img in images:
        h, w = img.shape[:2]
        page = doc.new_page(width=w * 72 / dpi, height=h * 72 / dpi)
        ok, data = (cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, jpeg]) if jpeg
                    else cv2.imencode(".png", img))
        assert ok
        page.insert_image(page.rect, stream=data.tobytes())
    out = doc.tobytes(deflate=True)
    doc.close()
    return out


def build(sc: Scenario) -> tuple[bytes, list[str], list[list[Truth]]]:
    """(scanned PDF, sheet codes in page order, ground truth per page)."""
    rng = random.Random(sc.seed)
    nrng = np.random.default_rng(sc.seed)
    codes = [f"B{sc.seed:03d}{i:05d}" for i in range(sc.sheets)]
    specs = [SheetSpec(code, "Benchmark", sc.name, f"Student {i + 1}", "A", sc.questions, sc.options)
             for i, code in enumerate(codes)]
    sheets_pdf = render_sheets(specs)
    images, truths = [], []
    with pymupdf.open(stream=sheets_pdf, filetype="pdf") as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=sc.dpi, colorspace=pymupdf.csGRAY)
            arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].copy()
            filled, truth = fill_sheet(arr, sc, rng)
            images.append(degrade(filled, sc, rng, nrng))
            truths.append(truth)
    return to_pdf(images, sc.dpi, sc.jpeg), codes, truths

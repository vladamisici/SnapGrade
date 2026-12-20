"""Synthetic "filled and scanned" sheets, for tests and for demo data.

    python -m omr.simulate sheets.pdf scan.pdf --seed 1

fills every page of a generated sheets PDF with random answers, degrades it like a phone
or office scanner would, and writes a scanned PDF the backend can grade.
"""
from __future__ import annotations

import argparse
import random
from dataclasses import dataclass

import cv2
import numpy as np
import pymupdf

from . import layout as L
from .reader import pdf_pages

Answer = int | list[int] | None


@dataclass
class Degrade:
    angle_deg: float = 0.0
    noise_sigma: float = 0.0
    shadow: float = 0.0          # 0..1, strength of a lighting gradient across the page
    blur: float = 0.0
    cover_markers: tuple[int, ...] = ()


def _px(v_mm: float, dpi: int) -> int:
    return int(round(v_mm * dpi / 25.4))


def fill_answers(page: np.ndarray, num_questions: int, num_options: int, answers: list[Answer],
                 dpi: int, ink: int = 35, rng: random.Random | None = None) -> np.ndarray:
    """Draw filled bubbles on a rendered sheet. `ink` is the grey level: 35 pen, ~130 faint pencil."""
    rng = rng or random.Random(0)
    img = page.copy()
    grid = L.bubble_layout(num_questions, num_options)
    for q, answer in enumerate(answers[:num_questions]):
        options = [] if answer is None else ([answer] if isinstance(answer, int) else list(answer))
        for o in options:
            b = grid[q][o]
            jitter = 0.25
            cx = _px(b.x + rng.uniform(-jitter, jitter), dpi)
            cy = _px(b.y + rng.uniform(-jitter, jitter), dpi)
            r = _px(L.BUBBLE_RADIUS_MM * rng.uniform(0.8, 0.95), dpi)
            cv2.circle(img, (cx, cy), r, int(ink), thickness=-1, lineType=cv2.LINE_AA)
    return img


def degrade(img: np.ndarray, d: Degrade, dpi: int, rng: np.random.Generator | None = None) -> np.ndarray:
    rng = rng or np.random.default_rng(0)
    out = img.astype(np.float32)
    for marker_id in d.cover_markers:  # a thumb or a torn corner over a marker
        x, y = L.marker_origin(marker_id)
        s = L.MARKER_SIZE_MM
        out[_px(y - 1, dpi):_px(y + s + 1, dpi), _px(x - 1, dpi):_px(x + s + 1, dpi)] = 240
    if d.shadow:
        h, w = out.shape
        ramp = np.linspace(1.0, 1.0 - d.shadow, w, dtype=np.float32)[None, :]
        ramp = ramp * np.linspace(1.0, 1.0 - d.shadow / 2, h, dtype=np.float32)[:, None]
        out *= ramp
    if d.angle_deg:
        h, w = out.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), d.angle_deg, 1.0)
        out = cv2.warpAffine(out, m, (w, h), borderValue=255)
    if d.blur:
        out = cv2.GaussianBlur(out, (0, 0), d.blur)
    if d.noise_sigma:
        out += rng.normal(0, d.noise_sigma, out.shape).astype(np.float32)
    return np.clip(out, 0, 255).astype(np.uint8)


def images_to_pdf(images: list[np.ndarray], dpi: int) -> bytes:
    doc = pymupdf.open()
    for img in images:
        h, w = img.shape[:2]
        page = doc.new_page(width=w * 72 / dpi, height=h * 72 / dpi)
        ok, png = cv2.imencode(".png", img)
        if not ok:
            raise RuntimeError("PNG encoding failed")
        page.insert_image(page.rect, stream=png.tobytes())
    data = doc.tobytes(deflate=True)
    doc.close()
    return data


def fake_scan(sheets_pdf: bytes, num_questions: int, num_options: int, answers_per_page: list[list[Answer]],
              dpi: int = 150, ink: int = 35, degrade_with: Degrade | None = None, seed: int = 0) -> bytes:
    """Fill each page of `sheets_pdf` with the matching answers and return a scanned PDF."""
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)
    pages = []
    for page, answers in zip(pdf_pages(sheets_pdf, dpi=dpi), answers_per_page):
        filled = fill_answers(page, num_questions, num_options, answers, dpi, ink=ink, rng=rng)
        pages.append(degrade(filled, degrade_with or Degrade(), dpi, nrng))
    return images_to_pdf(pages, dpi)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sheets_pdf")
    p.add_argument("scan_pdf")
    p.add_argument("--questions", type=int, required=True)
    p.add_argument("--options", type=int, default=4)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--angle", type=float, default=1.5)
    p.add_argument("--noise", type=float, default=6.0)
    p.add_argument("--shadow", type=float, default=0.25)
    args = p.parse_args()

    with open(args.sheets_pdf, "rb") as f:
        sheets = f.read()
    rng = random.Random(args.seed)
    count = pymupdf.open(stream=sheets, filetype="pdf").page_count
    answers = [[rng.randrange(args.options) for _ in range(args.questions)] for _ in range(count)]
    scan = fake_scan(sheets, args.questions, args.options, answers, seed=args.seed,
                     degrade_with=Degrade(angle_deg=args.angle, noise_sigma=args.noise, shadow=args.shadow))
    with open(args.scan_pdf, "wb") as f:
        f.write(scan)
    print(f"{count} pages written to {args.scan_pdf}")


if __name__ == "__main__":
    main()

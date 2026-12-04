"""Turning OMR readings into results, and the scan-batch job the worker runs."""
from __future__ import annotations

import copy
import logging
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from omr import reader

from .config import get_settings
from .db import SessionLocal
from .models import Quiz, Result, ScanBatch, ScanPage, Sheet, Variant

log = logging.getLogger("snapgrade.grading")


def to_grade(score: float, max_score: float) -> float:
    """Linear 1-10 scale: nothing right is 1, everything right is 10."""
    if max_score <= 0:
        return 1.0
    return round(1.0 + 9.0 * score / max_score, 2)


def weights_of(quiz: Quiz) -> list[float]:
    return list(quiz.weights) if quiz.weights else [1.0] * quiz.num_questions


def rescore(result: Result, quiz: Quiz, variant: Variant) -> None:
    """Recompute correctness, score, grade and status from the current answers."""
    weights = weights_of(quiz)
    answers = copy.deepcopy(result.answers)
    score = 0.0
    for item in answers:
        q = item["question"]
        item["correct"] = item["answer"] is not None and item["answer"] == variant.answer_key[q]
        if item["correct"]:
            score += weights[q]
    result.answers = answers  # reassign: JSON columns do not track in-place changes
    result.score = score
    result.max_score = float(sum(weights))
    result.grade = to_grade(score, result.max_score)
    result.status = "needs_review" if any(a["needs_review"] for a in answers) else "graded"


def answers_from_reading(reading: reader.SheetReading) -> list[dict]:
    return [{
        "question": q.question,
        "detected": q.answer,
        "answer": q.answer,
        "status": q.status,
        "confidence": q.confidence,
        "needs_review": q.needs_review,
        "fills": q.fills,
        "correct": False,
        "reviewed_by": None,
    } for q in reading.questions]


def set_answer(result: Result, question: int, answer: int | None, user_id: int) -> None:
    answers = copy.deepcopy(result.answers)
    item = answers[question]
    item["answer"] = answer
    item["needs_review"] = False
    item["reviewed_by"] = user_id
    result.answers = answers
    rescore(result, result.sheet.quiz, result.sheet.variant)


def storage_path(*parts: str) -> Path:
    path = get_settings().storage_dir.joinpath(*parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _save_png(path: Path, img: np.ndarray) -> None:
    ok, png = cv2.imencode(".png", img)
    if not ok:
        raise RuntimeError("PNG encoding failed")
    path.write_bytes(png.tobytes())


def _grade_page(db: Session, batch: ScanBatch, quiz: Quiz, index: int, gray: np.ndarray) -> ScanPage:
    page = ScanPage(batch_id=batch.id, page_index=index, status="rejected")
    db.add(page)
    db.flush()
    image_path = storage_path("pages", f"{page.id}.png")
    try:
        registered = reader.register(gray)
    except reader.RejectedPage as exc:
        # Keep a smaller copy of what came in, so the teacher can see why.
        scale = 1200 / max(gray.shape)
        _save_png(image_path, cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA))
        page.image_path, page.reject_reason = str(image_path), str(exc)
        return page

    _save_png(image_path, registered.image)
    page.image_path, page.aligned = str(image_path), True

    if registered.code is None:
        page.reject_reason = "codul QR nu a putut fi citit"
        return page
    sheet = db.scalar(select(Sheet).where(Sheet.code == registered.code))
    if sheet is None:
        page.reject_reason = f"cod QR necunoscut ({registered.code})"
        return page
    if sheet.quiz_id != quiz.id:
        page.reject_reason = "foaia aparține altui test"
        return page
    page.sheet_id = sheet.id
    existing = db.scalar(select(Result).where(Result.sheet_id == sheet.id))
    if existing is not None:
        page.reject_reason = "foaia a fost deja scanată; ștergeți rezultatul vechi ca s-o rescanați"
        return page

    try:
        reading = reader.score(registered.image, quiz.num_questions, quiz.num_options,
                               get_settings().review_threshold)
    except reader.RejectedPage as exc:
        page.reject_reason = str(exc)
        return page

    page.reading = reading.to_dict()
    result = Result(sheet_id=sheet.id, scan_page_id=page.id, answers=answers_from_reading(reading), status="graded")
    result.sheet = sheet
    rescore(result, quiz, sheet.variant)
    db.add(result)
    page.status = result.status
    return page


def process_batch(batch_id: int) -> None:
    """Grade every page of an uploaded PDF. Runs in the RQ worker (or in-process without Redis)."""
    settings = get_settings()
    with SessionLocal() as db:
        batch = db.get(ScanBatch, batch_id)
        if batch is None:
            log.warning("batch %s vanished", batch_id)
            return
        quiz = db.get(Quiz, batch.quiz_id)
        batch.status, batch.error = "processing", None
        db.commit()
        try:
            for index, gray in enumerate(reader.pdf_pages(batch.file_path, dpi=settings.scan_dpi)):
                try:
                    _grade_page(db, batch, quiz, index, gray)
                except Exception:  # one bad page must not lose the rest of the batch
                    log.exception("page %s of batch %s failed", index, batch_id)
                    db.rollback()
                    db.add(ScanPage(batch_id=batch.id, page_index=index, status="rejected",
                                    reject_reason="eroare internă la procesarea paginii"))
                batch.processed_pages = index + 1
                batch.page_count = max(batch.page_count, index + 1)
                db.commit()
            batch.status = "done"
        except Exception as exc:
            log.exception("batch %s failed", batch_id)
            db.rollback()
            batch = db.get(ScanBatch, batch_id)
            batch.status, batch.error = "failed", f"{type(exc).__name__}: {exc}"
        batch.finished_at = datetime.now(timezone.utc)
        db.commit()

from pathlib import Path

import cv2
import numpy as np
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import current_user, get_quiz_for_staff
from ..grading import storage_path
from ..jobs import enqueue_batch
from ..models import ScanBatch, ScanPage, User
from ..schemas import BatchDetailOut, BatchOut, PageOut

router = APIRouter(tags=["scans"])
CHUNK = 1 << 20


@router.post("/quizzes/{quiz_id}/scans", response_model=BatchOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_scan(quiz_id: int, background: BackgroundTasks, file: UploadFile = File(...),
                      db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Upload the scanner's PDF. Grading runs in the background; poll GET /scans/{id}."""
    quiz = get_quiz_for_staff(db, quiz_id, user)
    limit = get_settings().max_upload_mb * CHUNK
    batch = ScanBatch(quiz_id=quiz.id, uploaded_by=user.id, filename=file.filename or "scan.pdf", file_path="")
    db.add(batch)
    db.flush()
    path = storage_path("batches", str(batch.id), "scan.pdf")
    size = 0
    with path.open("wb") as out:
        head = await file.read(CHUNK)
        if not head.startswith(b"%PDF"):
            db.rollback()
            path.unlink(missing_ok=True)
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Fișierul nu este PDF")
        while head:
            size += len(head)
            if size > limit:
                db.rollback()
                out.close()
                path.unlink(missing_ok=True)
                raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Fișier prea mare")
            out.write(head)
            head = await file.read(CHUNK)
    batch.file_path = str(path)
    db.commit()
    enqueue_batch(batch.id, background)
    return batch


@router.get("/quizzes/{quiz_id}/scans", response_model=list[BatchOut])
def list_batches(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    quiz = get_quiz_for_staff(db, quiz_id, user)
    return db.scalars(select(ScanBatch).where(ScanBatch.quiz_id == quiz.id).order_by(ScanBatch.id.desc())).all()


@router.get("/scans/{batch_id}", response_model=BatchDetailOut)
def get_batch(batch_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    batch = db.get(ScanBatch, batch_id)
    if batch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Încărcare inexistentă")
    get_quiz_for_staff(db, batch.quiz_id, user)
    return batch


@router.get("/quizzes/{quiz_id}/rejected", response_model=list[PageOut])
def rejected_pages(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Pages that were not graded, with the reason: missing markers, unreadable QR, blank, duplicate."""
    quiz = get_quiz_for_staff(db, quiz_id, user)
    return db.scalars(select(ScanPage).join(ScanBatch)
                      .where(ScanBatch.quiz_id == quiz.id, ScanPage.status == "rejected")
                      .order_by(ScanPage.batch_id, ScanPage.page_index)).all()


def png_response(img: np.ndarray) -> Response:
    ok, png = cv2.imencode(".png", img)
    if not ok:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Imagine invalidă")
    return Response(png.tobytes(), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


def load_page_image(page: ScanPage) -> np.ndarray:
    if not page.image_path or not Path(page.image_path).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Imaginea paginii lipsește")
    img = cv2.imread(page.image_path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Imaginea paginii nu poate fi citită")
    return img


@router.get("/pages/{page_id}/image.png")
def page_image(page_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    page = db.get(ScanPage, page_id)
    if page is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pagină inexistentă")
    get_quiz_for_staff(db, page.batch.quiz_id, user)
    return png_response(load_page_image(page))

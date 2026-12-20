import csv
import io
import statistics
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from omr import layout, reader
from omr.layout import OPTION_LETTERS

from ..db import get_db
from ..deps import current_user, get_quiz_for_staff, get_result_for
from ..grading import set_answer
from ..models import Appeal, Result, ScanPage, Sheet, User
from ..schemas import (AnswerOut, AppealIn, AppealOut, AppealResolveIn, QuestionStat, ResultOut, ReviewIn,
                       ReviewItem, StatsOut)
from .scans import load_page_image, png_response

router = APIRouter(tags=["results"])


def _out(result: Result, detail: bool = False) -> ResultOut:
    sheet = result.sheet
    confidences = [a["confidence"] for a in result.answers] or [0.0]
    out = ResultOut(id=result.id, quiz_id=sheet.quiz_id, quiz_title=sheet.quiz.title, student_id=sheet.student_id,
                    student_name=sheet.student.name, student_email=sheet.student.email,
                    variant=sheet.variant.label, sheet_code=sheet.code, num_questions=sheet.quiz.num_questions,
                    num_options=sheet.quiz.num_options,
                    avg_confidence=round(sum(confidences) / len(confidences), 3), score=result.score,
                    max_score=result.max_score, grade=result.grade, status=result.status)
    if detail:
        out.answers = [AnswerOut(**{k: a[k] for k in AnswerOut.model_fields if k in a}) for a in result.answers]
        out.answer_key = list(sheet.variant.answer_key)
    return out


def _quiz_results(db: Session, quiz_id: int) -> list[Result]:
    return db.scalars(select(Result).join(Sheet).join(User, Sheet.student_id == User.id)
                      .where(Sheet.quiz_id == quiz_id).order_by(User.name, User.id)).all()


@router.get("/quizzes/{quiz_id}/results", response_model=list[ResultOut])
def quiz_results(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    quiz = get_quiz_for_staff(db, quiz_id, user)
    return [_out(r) for r in _quiz_results(db, quiz.id)]


@router.get("/me/results", response_model=list[ResultOut])
def my_results(db: Session = Depends(get_db), user: User = Depends(current_user)):
    results = db.scalars(select(Result).join(Sheet).where(Sheet.student_id == user.id)
                         .order_by(Result.updated_at.desc())).all()
    return [_out(r) for r in results]


@router.get("/results/{result_id}", response_model=ResultOut)
def get_result(result_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    result, _ = get_result_for(db, result_id, user)
    return _out(result, detail=True)


@router.delete("/results/{result_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_result(result_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Drop a result so the sheet can be scanned again."""
    result, _ = get_result_for(db, result_id, user, staff_only=True)
    db.delete(result)
    db.commit()


def _page_of(db: Session, result: Result) -> ScanPage:
    page = db.get(ScanPage, result.scan_page_id) if result.scan_page_id else None
    if page is None or not page.aligned:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lucrarea scanată nu mai este disponibilă")
    return page


@router.get("/results/{result_id}/image.png")
def result_image(result_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    result, _ = get_result_for(db, result_id, user)
    return png_response(load_page_image(_page_of(db, result)))


@router.get("/results/{result_id}/layout")
def result_layout(result_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Where every bubble is on the aligned scan, in mm, so a page can draw over image.png.

    image.png is the whole page warped to A4 (page_w_mm x page_h_mm), so an SVG with
    viewBox="0 0 page_w_mm page_h_mm" laid over it lines up with the bubbles.
    """
    result, is_staff = get_result_for(db, result_id, user)
    quiz = result.sheet.quiz
    grid = layout.bubble_layout(quiz.num_questions, quiz.num_options)
    return {
        "page_w_mm": layout.PAGE_W_MM,
        "page_h_mm": layout.PAGE_H_MM,
        "bubble_radius_mm": layout.BUBBLE_RADIUS_MM,
        "bubbles": [[{"x": round(b.x, 2), "y": round(b.y, 2)} for b in row] for row in grid],
        "has_image": bool(result.scan_page_id),
        "can_edit": is_staff,
    }


@router.get("/results/{result_id}/questions/{question}/crop.png")
def question_crop(result_id: int, question: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    result, _ = get_result_for(db, result_id, user)
    quiz = result.sheet.quiz
    if not 0 <= question < quiz.num_questions:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Întrebare inexistentă")
    img = load_page_image(_page_of(db, result))
    return png_response(reader.crop_question(img, quiz.num_questions, quiz.num_options, question))


@router.get("/quizzes/{quiz_id}/review", response_model=list[ReviewItem])
def review_queue(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Every answer the reader was not sure about, least confident first."""
    quiz = get_quiz_for_staff(db, quiz_id, user)
    items = []
    for result in _quiz_results(db, quiz.id):
        if result.status != "needs_review":
            continue
        for a in result.answers:
            if a["needs_review"]:
                items.append(ReviewItem(
                    result_id=result.id, student_name=result.sheet.student.name, variant=result.sheet.variant.label,
                    question=a["question"], status=a["status"], detected=a["detected"],
                    confidence=a["confidence"], fills=a["fills"],
                    crop_url=f"/api/results/{result.id}/questions/{a['question']}/crop.png"))
    return sorted(items, key=lambda i: (i.confidence, i.result_id, i.question))


@router.post("/results/{result_id}/review", response_model=ResultOut)
def review_answer(result_id: int, body: ReviewIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Confirm or correct one answer. answer=null records that no answer counts."""
    result, _ = get_result_for(db, result_id, user, staff_only=True)
    quiz = result.sheet.quiz
    if body.question >= quiz.num_questions or (body.answer is not None and body.answer >= quiz.num_options):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Întrebare sau opțiune inexistentă")
    set_answer(result, body.question, body.answer, user.id)
    db.commit()
    return _out(result, detail=True)


@router.get("/quizzes/{quiz_id}/export.csv")
def export_csv(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    quiz = get_quiz_for_staff(db, quiz_id, user)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["email", "nume", "varianta", "punctaj", "punctaj_maxim", "nota", "stare"]
               + [f"Q{i + 1}" for i in range(quiz.num_questions)])
    for r in _quiz_results(db, quiz.id):
        letters = ["" if a["answer"] is None else OPTION_LETTERS[a["answer"]] for a in r.answers]
        w.writerow([r.sheet.student.email, r.sheet.student.name, r.sheet.variant.label, f"{r.score:g}",
                    f"{r.max_score:g}", f"{r.grade:.2f}", r.status] + letters)
    # utf-8 with BOM so Excel shows Romanian diacritics correctly
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="note-test-{quiz.id}.csv"'})


@router.get("/quizzes/{quiz_id}/stats", response_model=StatsOut)
def quiz_stats(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    quiz = get_quiz_for_staff(db, quiz_id, user)
    results = _quiz_results(db, quiz.id)
    grades = [r.grade for r in results]
    distribution = {str(b): 0 for b in range(1, 11)}
    for g in grades:
        distribution[str(min(10, max(1, int(round(g)))))] += 1
    questions = []
    for q in range(quiz.num_questions):
        answers = [r.answers[q] for r in results]
        n = len(answers) or 1
        questions.append(QuestionStat(question=q,
                                      correct_rate=round(sum(a["correct"] for a in answers) / n, 3),
                                      blank_rate=round(sum(a["answer"] is None for a in answers) / n, 3)))
    # Ranking with a SQL window function (works on PostgreSQL and SQLite).
    rank = func.rank().over(order_by=Result.score.desc()).label("rank")
    rows = db.execute(select(rank, User.name, Result.score, Result.grade).select_from(Result).join(Sheet)
                      .join(User, Sheet.student_id == User.id).where(Sheet.quiz_id == quiz.id)
                      .order_by(rank, User.name)).all()
    return StatsOut(
        count=len(results),
        graded=sum(r.status == "graded" for r in results),
        needs_review=sum(r.status == "needs_review" for r in results),
        mean_grade=round(statistics.fmean(grades), 2) if grades else None,
        median_grade=round(statistics.median(grades), 2) if grades else None,
        min_grade=min(grades) if grades else None,
        max_grade=max(grades) if grades else None,
        distribution=distribution,
        questions=questions,
        ranking=[{"rank": rk, "name": name, "score": score, "grade": grade} for rk, name, score, grade in rows],
    )


# --- appeals ------------------------------------------------------------------------
def _appeal_out(a: Appeal) -> AppealOut:
    return AppealOut(id=a.id, result_id=a.result_id, student_name=a.result.sheet.student.name, question=a.question,
                     message=a.message, status=a.status, response=a.response, created_at=a.created_at,
                     resolved_at=a.resolved_at)


@router.post("/results/{result_id}/appeals", response_model=AppealOut, status_code=status.HTTP_201_CREATED)
def create_appeal(result_id: int, body: AppealIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    result, is_staff = get_result_for(db, result_id, user)
    if is_staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Contestațiile sunt depuse de studenți")
    if body.question >= result.sheet.quiz.num_questions:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Întrebare inexistentă")
    open_one = db.scalar(select(Appeal).where(Appeal.result_id == result.id, Appeal.question == body.question,
                                              Appeal.status == "open"))
    if open_one:
        raise HTTPException(status.HTTP_409_CONFLICT, "Există deja o contestație deschisă pentru această întrebare")
    appeal = Appeal(result_id=result.id, student_id=user.id, question=body.question, message=body.message)
    db.add(appeal)
    db.commit()
    return _appeal_out(appeal)


@router.get("/results/{result_id}/appeals", response_model=list[AppealOut])
def result_appeals(result_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    result, _ = get_result_for(db, result_id, user)
    return [_appeal_out(a) for a in db.scalars(select(Appeal).where(Appeal.result_id == result.id)
                                               .order_by(Appeal.created_at))]


@router.get("/quizzes/{quiz_id}/appeals", response_model=list[AppealOut])
def quiz_appeals(quiz_id: int, only_open: bool = True, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    quiz = get_quiz_for_staff(db, quiz_id, user)
    stmt = select(Appeal).join(Result).join(Sheet).where(Sheet.quiz_id == quiz.id)
    if only_open:
        stmt = stmt.where(Appeal.status == "open")
    return [_appeal_out(a) for a in db.scalars(stmt.order_by(Appeal.created_at))]


@router.post("/appeals/{appeal_id}/resolve", response_model=AppealOut)
def resolve_appeal(appeal_id: int, body: AppealResolveIn, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    appeal = db.get(Appeal, appeal_id)
    if appeal is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contestație inexistentă")
    result, _ = get_result_for(db, appeal.result_id, user, staff_only=True)
    if appeal.status != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "Contestația a fost deja soluționată")
    if body.accept and body.answer is not None:
        if body.answer >= result.sheet.quiz.num_options:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Opțiune inexistentă")
        set_answer(result, appeal.question, body.answer, user.id)
    appeal.status = "accepted" if body.accept else "rejected"
    appeal.response = body.response or None
    appeal.resolved_by = user.id
    appeal.resolved_at = datetime.now(timezone.utc)
    db.commit()
    return _appeal_out(appeal)

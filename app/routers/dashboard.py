"""One call for the teacher's dashboard: KPIs, quizzes and recent scan jobs across their courses."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import STAFF_ROLES, current_user
from ..models import Appeal, Course, CourseMember, Quiz, Result, ScanBatch, ScanPage, Sheet, User

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(current_user)):
    course_ids = list(db.scalars(select(CourseMember.course_id).where(CourseMember.user_id == user.id,
                                                                      CourseMember.role.in_(STAFF_ROLES))))
    courses = db.scalars(select(Course).where(Course.id.in_(course_ids)).order_by(Course.name)).all()
    quizzes = db.scalars(select(Quiz).where(Quiz.course_id.in_(course_ids)).order_by(Quiz.created_at.desc())).all()
    quiz_ids = [q.id for q in quizzes]

    results = db.execute(select(Sheet.quiz_id, Result.grade, Result.status).join(Result, Result.sheet_id == Sheet.id)
                         .where(Sheet.quiz_id.in_(quiz_ids))).all()
    sheets = dict(db.execute(select(Sheet.quiz_id, func.count()).where(Sheet.quiz_id.in_(quiz_ids))
                             .group_by(Sheet.quiz_id)).all())
    students = dict(db.execute(select(CourseMember.course_id, func.count())
                               .where(CourseMember.course_id.in_(course_ids), CourseMember.role == "student")
                               .group_by(CourseMember.course_id)).all())
    rejected = db.scalar(select(func.count()).select_from(ScanPage).join(ScanBatch)
                         .where(ScanBatch.quiz_id.in_(quiz_ids), ScanPage.status == "rejected")) or 0
    open_appeals = db.scalar(select(func.count()).select_from(Appeal).join(Result).join(Sheet)
                             .where(Sheet.quiz_id.in_(quiz_ids), Appeal.status == "open")) or 0
    batches = db.scalars(select(ScanBatch).where(ScanBatch.quiz_id.in_(quiz_ids))
                         .order_by(ScanBatch.id.desc()).limit(10)).all()

    grades = [g for _, g, _ in results]
    buckets = {"1-4": 0, "5-6": 0, "7-8": 0, "9-10": 0}
    for g in grades:
        buckets["1-4" if g < 5 else "5-6" if g < 7 else "7-8" if g < 9 else "9-10"] += 1

    def quiz_row(q: Quiz) -> dict:
        mine = [(g, s) for qid, g, s in results if qid == q.id]
        return {
            "id": q.id, "title": q.title, "course_id": q.course_id, "course": q.course.name,
            "num_questions": q.num_questions, "num_options": q.num_options,
            "created_at": q.created_at,
            "variants": [{"id": v.id, "label": v.label, "answer_key": v.answer_key} for v in q.variants],
            "students": students.get(q.course_id, 0),
            "sheets": sheets.get(q.id, 0),
            "results": len(mine),
            "needs_review": sum(s == "needs_review" for _, s in mine),
            "avg_grade": round(sum(g for g, _ in mine) / len(mine), 2) if mine else None,
        }

    def batch_row(b: ScanBatch) -> dict:
        statuses = [p.status for p in b.pages]
        return {
            "id": b.id, "quiz_id": b.quiz_id, "filename": b.filename, "status": b.status,
            "pages": b.page_count, "graded": statuses.count("graded"),
            "needs_review": statuses.count("needs_review"), "rejected": statuses.count("rejected"),
            "created_at": b.created_at, "error": b.error,
        }

    return {
        "user": {"id": user.id, "name": user.name, "role": user.role},
        "courses": [{"id": c.id, "name": c.name, "code": c.code, "students": students.get(c.id, 0)} for c in courses],
        "quizzes": [quiz_row(q) for q in quizzes],
        "recent_batches": [batch_row(b) for b in batches],
        "kpi": {
            "quizzes": len(quizzes),
            "results": len(results),
            "rejected_pages": rejected,
            "needs_review": sum(s == "needs_review" for _, _, s in results),
            "open_appeals": open_appeals,
            "avg_grade": round(sum(grades) / len(grades), 2) if grades else None,
            "pass_rate": round(100 * sum(g >= 5 for g in grades) / len(grades), 1) if grades else None,
            "buckets": buckets,
        },
    }

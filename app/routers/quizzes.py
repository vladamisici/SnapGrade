import secrets

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from omr.sheet_pdf import SheetSpec, render_sheets

from ..db import get_db
from ..deps import current_user, get_quiz_for_staff, require_course_staff
from ..grading import rescore
from ..models import CourseMember, Quiz, Result, Sheet, User, Variant
from ..schemas import AnswerKeyIn, QuizIn, QuizOut, SheetOut, SheetsIn, VariantIn, VariantOut

router = APIRouter(tags=["quizzes"])


def _check_key(quiz: Quiz, key: list[int]) -> None:
    if len(key) != quiz.num_questions:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Baremul are {len(key)} răspunsuri, testul are {quiz.num_questions} întrebări")
    if any(k >= quiz.num_options for k in key):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Barem cu opțiuni inexistente")


@router.post("/quizzes", response_model=QuizOut, status_code=status.HTTP_201_CREATED)
def create_quiz(body: QuizIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_course_staff(db, body.course_id, user, teacher_only=True)
    if body.weights is not None and (len(body.weights) != body.num_questions or min(body.weights) < 0):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Punctaje invalide")
    quiz = Quiz(course_id=body.course_id, title=body.title, num_questions=body.num_questions,
                num_options=body.num_options, weights=body.weights, created_by=user.id)
    labels = set()
    for v in body.variants:
        _check_key(quiz, v.answer_key)
        if v.label in labels:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Variantă duplicată {v.label}")
        labels.add(v.label)
        quiz.variants.append(Variant(label=v.label, answer_key=v.answer_key))
    db.add(quiz)
    db.commit()
    return quiz


@router.get("/courses/{course_id}/quizzes", response_model=list[QuizOut])
def course_quizzes(course_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_course_staff(db, course_id, user)
    return db.scalars(select(Quiz).where(Quiz.course_id == course_id).order_by(Quiz.created_at.desc())).all()


@router.get("/quizzes/{quiz_id}", response_model=QuizOut)
def get_quiz(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return get_quiz_for_staff(db, quiz_id, user)


@router.delete("/quizzes/{quiz_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quiz(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.delete(get_quiz_for_staff(db, quiz_id, user, teacher_only=True))
    db.commit()


@router.post("/quizzes/{quiz_id}/variants", response_model=VariantOut, status_code=status.HTTP_201_CREATED)
def add_variant(quiz_id: int, body: VariantIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    quiz = get_quiz_for_staff(db, quiz_id, user, teacher_only=True)
    _check_key(quiz, body.answer_key)
    if any(v.label == body.label for v in quiz.variants):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Varianta {body.label} există deja")
    variant = Variant(quiz_id=quiz.id, label=body.label, answer_key=body.answer_key)
    db.add(variant)
    db.commit()
    return variant


@router.put("/variants/{variant_id}/key", response_model=VariantOut)
def update_key(variant_id: int, body: AnswerKeyIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Fix a wrong answer key: every result already graded on this variant is recomputed."""
    variant = db.get(Variant, variant_id)
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variantă inexistentă")
    quiz = get_quiz_for_staff(db, variant.quiz_id, user, teacher_only=True)
    _check_key(quiz, body.answer_key)
    variant.answer_key = body.answer_key
    results = db.scalars(select(Result).join(Sheet).where(Sheet.variant_id == variant.id)).all()
    for result in results:
        rescore(result, quiz, variant)
    db.commit()
    return variant


@router.post("/quizzes/{quiz_id}/sheets", response_model=list[SheetOut])
def create_sheets(quiz_id: int, body: SheetsIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """One sheet per student of the course who has none yet. Existing sheets keep their code."""
    quiz = get_quiz_for_staff(db, quiz_id, user)
    if not quiz.variants:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Adăugați cel puțin o variantă cu barem")
    if body.mode == "single":
        variants = [v for v in quiz.variants if v.id == body.variant_id]
        if not variants:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "variant_id invalid pentru acest test")
    else:
        variants = list(quiz.variants)

    students = db.scalars(select(User).join(CourseMember, CourseMember.user_id == User.id)
                          .where(CourseMember.course_id == quiz.course_id, CourseMember.role == "student")
                          .order_by(User.name, User.id)).all()
    have = set(db.scalars(select(Sheet.student_id).where(Sheet.quiz_id == quiz.id)))
    for i, student in enumerate(students):
        if student.id not in have:
            db.add(Sheet(quiz_id=quiz.id, variant_id=variants[i % len(variants)].id,
                         student_id=student.id, code=secrets.token_hex(6).upper()))
    db.commit()
    return list_sheets(quiz_id, db, user)


@router.get("/quizzes/{quiz_id}/sheets", response_model=list[SheetOut])
def list_sheets(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    quiz = get_quiz_for_staff(db, quiz_id, user)
    sheets = db.scalars(select(Sheet).join(User, Sheet.student_id == User.id)
                        .where(Sheet.quiz_id == quiz.id).order_by(User.name, User.id)).all()
    return [SheetOut(id=s.id, code=s.code, student_id=s.student_id, student_name=s.student.name,
                     variant=s.variant.label) for s in sheets]


def _pdf(specs: list[SheetSpec], filename: str) -> Response:
    return Response(render_sheets(specs), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{filename}"'})


def _spec(sheet: Sheet, quiz: Quiz) -> SheetSpec:
    return SheetSpec(code=sheet.code, quiz_title=quiz.title, course_name=quiz.course.name,
                     student_name=sheet.student.name, variant_label=sheet.variant.label,
                     num_questions=quiz.num_questions, num_options=quiz.num_options)


@router.get("/quizzes/{quiz_id}/sheets.pdf")
def sheets_pdf(quiz_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    quiz = get_quiz_for_staff(db, quiz_id, user)
    sheets = db.scalars(select(Sheet).join(User, Sheet.student_id == User.id)
                        .where(Sheet.quiz_id == quiz.id).order_by(User.name, User.id)).all()
    if not sheets:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nu există foi generate pentru acest test")
    return _pdf([_spec(s, quiz) for s in sheets], f"foi-test-{quiz.id}.pdf")


@router.get("/sheets/{sheet_id}.pdf")
def sheet_pdf(sheet_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    sheet = db.get(Sheet, sheet_id)
    if sheet is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foaie inexistentă")
    quiz = get_quiz_for_staff(db, sheet.quiz_id, user)
    return _pdf([_spec(sheet, quiz)], f"foaie-{sheet.code}.pdf")

"""Demo data for presenting SnapGrade:  python -m app.demo --reset

Creates a teacher, a course with students, a quiz with variants A and B, the printable
sheets, and one scanned batch already graded (with the cases worth showing: a double mark,
an erasure, a circled bubble, a faint pencil sheet, a blank sheet that is rejected) plus a
student appeal. A second scanned PDF is written for uploading live during the demo.

Everything is written to demo_out/ (not committed). --reset wipes the database and storage
first: never run it against real data.
"""
from __future__ import annotations

import argparse
import random
import shutil
from pathlib import Path

import numpy as np
from sqlalchemy import select

from bench.synthetic import _draw_mark, to_pdf
from omr import layout as L
from omr.reader import pdf_pages
from omr.sheet_pdf import SheetSpec, render_sheets

from .config import get_settings
from .db import Base, SessionLocal, engine, init_db
from .grading import process_batch, storage_path
from .models import Appeal, Course, CourseMember, Quiz, Result, ScanBatch, Sheet, User, Variant
from .security import hash_password

# Demo accounts (local demo only). Every student account uses STUDENT_PASSWORD.
TEACHER_EMAIL = "profesor@snapgrade.demo"
TEACHER_PASSWORD = "Profesor#2026"
STUDENT_PASSWORD = "Student#2026"
STUDENTS = [
    ("ana.ionescu@e-uvt.ro", "Ana Ionescu"),
    ("bogdan.pop@e-uvt.ro", "Bogdan Pop"),
    ("cristina.stan@e-uvt.ro", "Cristina Stan"),
    ("dan.marinescu@e-uvt.ro", "Dan Marinescu"),
    ("elena.radu@e-uvt.ro", "Elena Radu"),
    ("florin.serban@e-uvt.ro", "Florin Șerban"),
    ("gabriela.tudor@e-uvt.ro", "Gabriela Tudor"),
    ("horia.munteanu@e-uvt.ro", "Horia Munteanu"),
]
KEY_A = "ACBDABCDACBADCBADCAB"
KEY_B = "DBCADCBADBCADBCADCBA"
DPI = 200
OUT = Path("demo_out")


def _reset() -> None:
    Base.metadata.drop_all(bind=engine)
    shutil.rmtree(get_settings().storage_dir, ignore_errors=True)
    shutil.rmtree(OUT, ignore_errors=True)


def _user(db, email: str, name: str, role: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, name=name, role=role)
        db.add(user)
    user.password_hash = hash_password(password)
    db.flush()
    return user


Plan = list[list[tuple[str, int]]]  # per question: the marks drawn on it, as (kind, option)


def _fill(page: np.ndarray, quiz: Quiz, plan: Plan, ink: int, rng: random.Random) -> np.ndarray:
    img = page.copy()
    grid = L.bubble_layout(quiz.num_questions, quiz.num_options)
    r = L.BUBBLE_RADIUS_MM * DPI / 25.4
    px = lambda mm: mm * DPI / 25.4  # noqa: E731
    for q, marks in enumerate(plan):
        for kind, o in marks:
            b = grid[q][o]
            _draw_mark(img, kind, px(b.x), px(b.y), r, ink, rng)
    return img


def _scan(images: list[np.ndarray], rng: random.Random) -> bytes:
    """A flatbed scan: slight skew, a little noise."""
    import cv2

    out = []
    for img in images:
        h, w = img.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-1.5, 1.5), 1.0)
        rotated = cv2.warpAffine(img.astype(np.float32), m, (w, h), borderValue=255)
        noisy = rotated + np.random.default_rng(rng.randrange(1 << 30)).normal(0, 3, rotated.shape)
        out.append(np.clip(noisy, 0, 255).astype(np.uint8))
    return to_pdf(out, DPI, jpeg=85)


def plan_for(key: list[int], case: str, rng: random.Random) -> Plan:
    """What a student marks: mostly right, a few wrong, plus the case this student shows off."""
    if case == "blank":
        return [[] for _ in key]
    plan: Plan = []
    for k in key:
        answer = k if rng.random() < 0.75 else rng.choice([o for o in range(4) if o != k])
        plan.append([("full", answer)])
    if case == "double":      # two bubbles filled on question 5
        plan[4] = [("full", key[4]), ("full", (key[4] + 1) % 4)]
    elif case == "erasure":   # question 3: first answer rubbed out, the right one filled
        plan[2] = [("erased", (key[2] + 2) % 4), ("full", key[2])]
    elif case == "circled":   # question 8: the answer circled instead of filled
        plan[7] = [("ring", key[7])]
    return plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="wipe database, storage and demo_out first")
    args = parser.parse_args()
    if args.reset:
        _reset()
    init_db()
    OUT.mkdir(exist_ok=True)
    rng = random.Random(2026)

    with SessionLocal() as db:
        if db.scalar(select(Course).where(Course.code == "TW-DEMO")):
            raise SystemExit("Datele demo există deja. Rulează cu --reset ca să le refaci.")
        teacher = _user(db, TEACHER_EMAIL, "Prof. Adriana Popescu", "teacher", TEACHER_PASSWORD)
        course = Course(name="Tehnologii Web (ID, Anul III)", code="TW-DEMO", created_by=teacher.id)
        course.members.append(CourseMember(user_id=teacher.id, role="teacher"))
        db.add(course)
        db.flush()
        students = []
        for email, name in STUDENTS:
            s = _user(db, email, name, "student", STUDENT_PASSWORD)
            db.add(CourseMember(course_id=course.id, user_id=s.id, role="student"))
            students.append(s)

        to_idx = lambda key: [L.OPTION_LETTERS.index(c) for c in key]  # noqa: E731
        quiz = Quiz(course_id=course.id, title="Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
                    num_questions=len(KEY_A), num_options=4, created_by=teacher.id)
        quiz.variants = [Variant(label="A", answer_key=to_idx(KEY_A)), Variant(label="B", answer_key=to_idx(KEY_B))]
        db.add(quiz)
        db.flush()
        sheets = []
        for i, s in enumerate(sorted(students, key=lambda u: (u.name, u.id))):
            sheet = Sheet(quiz_id=quiz.id, variant_id=quiz.variants[i % 2].id, student_id=s.id,
                          code=f"DEMO{i + 1:04d}")
            db.add(sheet)
            sheets.append(sheet)
        db.flush()

        specs = [SheetSpec(sh.code, quiz.title, course.name, sh.student.name, sh.variant.label,
                           quiz.num_questions, quiz.num_options) for sh in sheets]
        sheets_pdf = render_sheets(specs)
        (OUT / "foi-de-raspuns.pdf").write_bytes(sheets_pdf)
        pages = list(pdf_pages(sheets_pdf, dpi=DPI))

        cases = ["clean", "double", "erasure", "circled", "pencil", "clean", "blank", "clean"]
        filled = []
        for sh, page, case in zip(sheets, pages, cases):
            plan = plan_for(sh.variant.answer_key, case, rng)
            ink = rng.randint(140, 165) if case == "pencil" else rng.randint(20, 50)
            filled.append(_fill(page, quiz, plan, ink, rng))

        # Lot 1 (graded now): the first seven sheets, the blank one included.
        lot1 = _scan(filled[:7], rng)
        batch = ScanBatch(quiz_id=quiz.id, uploaded_by=teacher.id, filename="sesiune-tw-lot1.pdf", file_path="")
        db.add(batch)
        db.flush()
        path = storage_path("batches", str(batch.id), "scan.pdf")
        path.write_bytes(lot1)
        batch.file_path = str(path)
        db.commit()
        batch_id = batch.id
        quiz_id = quiz.id
        # Lot 2 (upload it live): the last student, plus the one whose sheet came in blank, refilled.
        refill = _fill(pages[6], quiz, plan_for(sheets[6].variant.answer_key, "clean", rng), 35, rng)
        (OUT / "scan-lot2-de-incarcat-live.pdf").write_bytes(_scan([refill, filled[7]], rng))
        (OUT / "scan-lot1.pdf").write_bytes(lot1)
        (OUT / "studenti.csv").write_text("email,nume\n" + "".join(f"{e},{n}\n" for e, n in STUDENTS), encoding="utf-8")

    process_batch(batch_id)

    with SessionLocal() as db:
        # A student appeal on a question the reader marked wrong, for the appeals section.
        ana = db.scalar(select(User).where(User.email == STUDENTS[0][0]))
        result = db.scalar(select(Result).join(Sheet).where(Sheet.quiz_id == quiz_id, Sheet.student_id == ana.id))
        if result is not None:
            wrong = next((a["question"] for a in result.answers if not a["correct"]), 0)
            db.add(Appeal(result_id=result.id, student_id=ana.id, question=wrong,
                          message="Am completat clar altă variantă; cred că a fost citită greșit. Vă rog să reverificați."))
            db.commit()
        pages = db.scalars(select(ScanBatch).where(ScanBatch.id == batch_id)).one().pages
        summary = {s: sum(p.status == s for p in pages) for s in ("graded", "needs_review", "rejected")}

    print(f"""
Date demo create.
  Lot 1: {len(pages)} pagini -> {summary['graded']} notate, {summary['needs_review']} de verificat, {summary['rejected']} respinse
  Fișiere în {OUT.resolve()}:
    foi-de-raspuns.pdf               foile de tipărit (8 studenți, variante A/B)
    scan-lot2-de-incarcat-live.pdf   îl încarci din Dashboard în timpul prezentării
    studenti.csv                     exemplu de listă pentru import
  Conturi: profesor {TEACHER_EMAIL}, studenți cu emailurile din studenti.csv
  Parolele sunt în app/demo.py (TEACHER_PASSWORD, STUDENT_PASSWORD).
  Pornește serverul: uvicorn app.main:app  ->  http://localhost:8000
""")


if __name__ == "__main__":
    main()

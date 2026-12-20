"""Demo data for presenting SnapGrade:  python -m app.demo --reset

Creates a teacher, a course with 25 students, a quiz with variants A and B, the printable
sheets, one scanned batch already graded (a double mark, an erasure, a circled bubble, a faint
pencil sheet, a blank sheet that is rejected) plus a student appeal, and four more scanned
batches to upload live, each showing something different (see LOTS below).

Everything is written to demo_out/ (not committed), with a guide to the lots in
demo_out/CE-CONTINE-FIECARE-LOT.txt. --reset wipes the database and storage first: never run
it against real data.
"""
from __future__ import annotations

import argparse
import random
import shutil
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import select

from bench.synthetic import Scenario, _draw_mark, degrade, to_pdf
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
    # lot 1 (graded by this script) and lot 2
    ("ana.ionescu@e-uvt.ro", "Ana Ionescu"),
    ("bogdan.pop@e-uvt.ro", "Bogdan Pop"),
    ("cristina.stan@e-uvt.ro", "Cristina Stan"),
    ("dan.marinescu@e-uvt.ro", "Dan Marinescu"),
    ("elena.radu@e-uvt.ro", "Elena Radu"),
    ("florin.serban@e-uvt.ro", "Florin Șerban"),
    ("gabriela.tudor@e-uvt.ro", "Gabriela Tudor"),
    ("horia.munteanu@e-uvt.ro", "Horia Munteanu"),
    ("ioana.dumitrescu@e-uvt.ro", "Ioana Dumitrescu"),
    ("ion.vasilescu@e-uvt.ro", "Ion Vasilescu"),
    ("laura.constantin@e-uvt.ro", "Laura Constantin"),
    # lot 3
    ("mihai.georgescu@e-uvt.ro", "Mihai Georgescu"),
    ("andreea.popa@e-uvt.ro", "Andreea Popa"),
    ("radu.stoica@e-uvt.ro", "Radu Stoica"),
    ("simona.matei@e-uvt.ro", "Simona Matei"),
    ("tudor.neagu@e-uvt.ro", "Tudor Neagu"),
    # lot 4
    ("vlad.ene@e-uvt.ro", "Vlad Ene"),
    ("teodora.lungu@e-uvt.ro", "Teodora Lungu"),
    ("paul.barbu@e-uvt.ro", "Paul Barbu"),
    ("irina.nistor@e-uvt.ro", "Irina Nistor"),
    ("sorin.oprea@e-uvt.ro", "Sorin Oprea"),
    # lot 5
    ("alexandru.dobre@e-uvt.ro", "Alexandru Dobre"),
    ("diana.moldovan@e-uvt.ro", "Diana Moldovan"),
    ("cosmin.rusu@e-uvt.ro", "Cosmin Rusu"),
    ("bianca.ilie@e-uvt.ro", "Bianca Ilie"),
]
KEY_A = "ACBDABCDACBADCBADCAB"
KEY_B = "DBCADCBADBCADBCADCBA"
DPI = 200
OUT = Path("demo_out")

# The scanners the lots are "scanned" with.
FLATBED = Scenario("flatbed", "", dpi=DPI, angle=1.5, noise=3, jpeg=85)
PHONE = Scenario("phone", "", dpi=DPI, perspective=0.045, shadow=0.4, vignette=0.35, blur=0.7, noise=5, jpeg=70)


@dataclass
class Page:
    """One page of a lot: whose sheet, what is marked on it, and how it is scanned."""
    student: int                 # index in STUDENTS
    case: str                    # see plan_for
    scanner: Scenario | None = None  # None: the flatbed
    special: str = ""            # "upside_down" | "cover3" | "cover2"
    what: str = ""               # one line for the presenter guide


LOTS = [
    ("lot2-scanner-foi-bune.pdf",
     "Scaner, foi completate corect: totul se notează automat.",
     [Page(6, "clean", what="Gabriela Tudor: foaia ei din lotul 1 era goală; acum e completată și se notează"),
      Page(7, "clean", what="Horia Munteanu: foaie curată"),
      Page(8, "clean", what="Ioana Dumitrescu: foaie curată"),
      Page(9, "pencil", what="Ion Vasilescu: completată cu creion, se citește la fel de bine"),
      Page(10, "clean", what="Laura Constantin: foaie curată")]),
    ("lot3-poze-telefon.pdf",
     "Foi fotografiate cu telefonul: perspectivă, umbră, fundal de birou. Se aliniază după repere și se notează.",
     [Page(11, "clean", PHONE, what="Mihai Georgescu: poză din unghi, cu umbră"),
      Page(12, "clean", PHONE, what="Andreea Popa: poză din unghi, cu umbră"),
      Page(13, "pencil", PHONE, what="Radu Stoica: creion + poză cu telefonul"),
      Page(14, "clean", PHONE, what="Simona Matei: poză din unghi, cu umbră"),
      Page(15, "double", PHONE, what="Tudor Neagu: bulă dublă la întrebarea 5 -> merge la verificare")]),
    ("lot4-marcaje-dificile.pdf",
     "Studenți care nu umplu bulele cum trebuie. Ce e clar se notează, ce e nesigur ajunge în coada de verificare.",
     [Page(16, "ticks", what="Vlad Ene: bife în loc de bule umplute la 4 întrebări -> verificare"),
      Page(17, "faint", what="Teodora Lungu: creion foarte slab pe toată foaia -> se notează automat"),
      Page(18, "dots", what="Paul Barbu: doar un punct în bulă la câteva întrebări -> verificare"),
      Page(19, "circles", what="Irina Nistor: încercuiește răspunsurile în loc să le umple -> verificare"),
      Page(20, "messy", what="Sorin Oprea: ștersături și bule duble -> verificare")]),
    ("lot5-probleme-respinse.pdf",
     "Pagini cu probleme: unele se recuperează automat, altele sunt respinse cu motiv, nu notate greșit.",
     [Page(0, "clean", what="Ana Ionescu scanată a doua oară -> respinsă: foaia a fost deja scanată"),
      Page(21, "clean", special="cover3", what="Alexandru Dobre: trei colțuri acoperite -> respinsă: repere lipsă"),
      Page(22, "blank", what="Diana Moldovan: foaie necompletată -> respinsă: foaie goală"),
      Page(23, "clean", special="upside_down", what="Cosmin Rusu: foaie scanată cu susul în jos -> se notează normal"),
      Page(24, "clean", special="cover2", what="Bianca Ilie: două colțuri acoperite -> se aliniază din celelalte două")]),
]

Plan = list[list[tuple[str, int]]]  # per question: the marks drawn on it, as (kind, option)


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


def plan_for(key: list[int], case: str, rng: random.Random) -> Plan:
    """What a student marks: mostly right, a few wrong, plus the case this student shows off."""
    if case == "blank":
        return [[] for _ in key]
    plan: Plan = []
    for k in key:
        answer = k if rng.random() < 0.75 else rng.choice([o for o in range(4) if o != k])
        plan.append([("full", answer)])
    other = lambda q, d: (key[q] + d) % 4  # noqa: E731
    if case == "double":      # two bubbles filled on question 5
        plan[4] = [("full", key[4]), ("full", other(4, 1))]
    elif case == "erasure":   # question 3: first answer rubbed out, the right one filled
        plan[2] = [("erased", other(2, 2)), ("full", key[2])]
    elif case == "circled":   # question 8: the answer circled instead of filled
        plan[7] = [("ring", key[7])]
    elif case == "ticks":
        for q in (1, 6, 11, 16):
            plan[q] = [("check", key[q])]
    elif case == "dots":
        for q in (3, 9, 14):
            plan[q] = [("dot", key[q])]
        plan[18] = [("partial", key[18])]
    elif case == "circles":
        for q in (2, 8, 13):
            plan[q] = [("ring", key[q])]
        plan[17] = [("cross", key[17])]
    elif case == "messy":
        plan[0] = [("erased", other(0, 1)), ("full", key[0])]
        plan[5] = [("erased", other(5, 3)), ("full", key[5])]
        plan[10] = [("full", key[10]), ("full", other(10, 2))]
        plan[15] = [("scribble", key[15])]
    return plan


def _ink(case: str, rng: random.Random) -> int:
    if case == "faint":
        return rng.randint(160, 180)
    if case == "pencil":
        return rng.randint(130, 160)
    return rng.randint(20, 50)


def _scan_page(img: np.ndarray, page: Page, rng: random.Random, nrng: np.random.Generator) -> np.ndarray:
    sc = page.scanner or FLATBED
    if page.special == "cover3":
        sc = Scenario("cover3", "", dpi=DPI, angle=1.0, noise=3, cover_markers=3)
    elif page.special == "cover2":
        sc = Scenario("cover2", "", dpi=DPI, angle=1.0, noise=3, cover_markers=2)
    out = degrade(img, sc, rng, nrng)
    if page.special == "upside_down":
        out = cv2.rotate(out, cv2.ROTATE_180)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="wipe database, storage and demo_out first")
    args = parser.parse_args()
    if args.reset:
        _reset()
    init_db()
    OUT.mkdir(exist_ok=True)
    rng = random.Random(2026)
    nrng = np.random.default_rng(2026)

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
        # One sheet per student, in list order, variants alternating.
        sheets = []
        for i, s in enumerate(students):
            sheet = Sheet(quiz_id=quiz.id, variant_id=quiz.variants[i % 2].id, student_id=s.id, code=f"DEMO{i + 1:04d}")
            db.add(sheet)
            sheets.append(sheet)
        db.flush()

        specs = [SheetSpec(sh.code, quiz.title, course.name, sh.student.name, sh.variant.label,
                           quiz.num_questions, quiz.num_options) for sh in sheets]
        sheets_pdf = render_sheets(specs)
        (OUT / "foi-de-raspuns.pdf").write_bytes(sheets_pdf)
        blank_pages = list(pdf_pages(sheets_pdf, dpi=DPI))

        def filled(i: int, case: str) -> np.ndarray:
            return _fill(blank_pages[i], quiz, plan_for(sheets[i].variant.answer_key, case, rng), _ink(case, rng), rng)

        # Lot 1, graded now: the first seven students, one of them handing in a blank sheet.
        lot1_cases = ["clean", "double", "erasure", "circled", "pencil", "clean", "blank"]
        lot1_images = [filled(i, c) for i, c in enumerate(lot1_cases)]
        lot1 = to_pdf([degrade(img, FLATBED, rng, nrng) for img in lot1_images], DPI, FLATBED.jpeg)
        batch = ScanBatch(quiz_id=quiz.id, uploaded_by=teacher.id, filename="sesiune-tw-lot1.pdf", file_path="")
        db.add(batch)
        db.flush()
        path = storage_path("batches", str(batch.id), "scan.pdf")
        path.write_bytes(lot1)
        batch.file_path = str(path)
        db.commit()
        batch_id, quiz_id = batch.id, quiz.id
        (OUT / "lot1-deja-incarcat.pdf").write_bytes(lot1)

        # Lots 2-5, to upload live. Ana's page in lot 5 is her lot-1 sheet scanned again.
        for filename, _, pages in LOTS:
            images = []
            for p in pages:
                img = lot1_images[0] if (p.student == 0 and filename.startswith("lot5")) else filled(p.student, p.case)
                images.append(_scan_page(img, p, rng, nrng))
            (OUT / filename).write_bytes(to_pdf(images, DPI, 80))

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
        lot1_pages = db.scalars(select(ScanBatch).where(ScanBatch.id == batch_id)).one().pages
        summary = {s: sum(p.status == s for p in lot1_pages) for s in ("graded", "needs_review", "rejected")}

    guide = ["SnapGrade — loturile demo, în ordinea în care merită încărcate",
             "Le încarci din Dashboard, secțiunea 4, cu testul „Tehnologii Web — Test parțial” selectat.", "",
             "lot1-deja-incarcat.pdf (NU îl încărca: e deja corectat de comanda demo)",
             f"  {len(lot1_pages)} pagini: {summary['graded']} notate, {summary['needs_review']} de verificat "
             f"(bulă dublă, ștersătură, bulă încercuită), {summary['rejected']} respinsă (foaie goală).", ""]
    for filename, about, pages in LOTS:
        guide += [filename, f"  {about}"] + [f"  - pagina {n}: {p.what}" for n, p in enumerate(pages, 1)] + [""]
    guide += ["foi-de-raspuns.pdf: foile goale de tipărit, câte una pe student (25), variante A/B.",
              "studenti.csv: lista de studenți, ca exemplu pentru importul dintr-un curs nou.",
              "După un lot, deschide Note & Export CSV și dă click pe un student ca să vezi foaia cu răspunsurile marcate."]
    (OUT / "CE-CONTINE-FIECARE-LOT.txt").write_text("\n".join(guide) + "\n", encoding="utf-8")

    print(f"""
Date demo create.
  Lot 1 (deja corectat): {len(lot1_pages)} pagini -> {summary['graded']} notate, {summary['needs_review']} de verificat, {summary['rejected']} respinse
  Loturi de încărcat live în {OUT.resolve()}:
    {chr(10).join('    ' + f for f, _, _ in LOTS).strip()}
  Ce conține fiecare: {OUT / 'CE-CONTINE-FIECARE-LOT.txt'}
  Conturi: profesor {TEACHER_EMAIL}, studenți cu emailurile din studenti.csv
  Parolele sunt în app/demo.py (TEACHER_PASSWORD, STUDENT_PASSWORD).
  Pornește serverul: python -m uvicorn app.main:app  ->  http://localhost:8000
""")


if __name__ == "__main__":
    main()

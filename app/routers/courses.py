import csv
import io

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import course_role, current_user, require_course_staff
from ..models import Course, CourseMember, User
from ..schemas import CourseIn, CourseOut, ImportOut, MemberIn, MemberOut

router = APIRouter(prefix="/courses", tags=["courses"])
_email = TypeAdapter(EmailStr)


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(body: CourseIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "teacher":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Doar profesorii pot crea cursuri")
    course = Course(name=body.name, code=body.code, created_by=user.id)
    course.members.append(CourseMember(user_id=user.id, role="teacher"))
    db.add(course)
    db.commit()
    return CourseOut(id=course.id, name=course.name, code=course.code, my_role="teacher")


@router.get("", response_model=list[CourseOut])
def my_courses(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.execute(select(Course, CourseMember.role).join(CourseMember)
                      .where(CourseMember.user_id == user.id).order_by(Course.name)).all()
    return [CourseOut(id=c.id, name=c.name, code=c.code, my_role=role) for c, role in rows]


@router.get("/{course_id}", response_model=CourseOut)
def get_course(course_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    course = db.get(Course, course_id)
    role = course_role(db, course_id, user) if course else None
    if course is None or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Curs inexistent")
    return CourseOut(id=course.id, name=course.name, code=course.code, my_role=role)


def _add_member(db: Session, course_id: int, email: str, name: str | None, role: str) -> bool:
    """True if added, False if already a member."""
    email = email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, name=name or email.split("@")[0], role=role)
        db.add(user)
        db.flush()
    exists = db.scalar(select(CourseMember).where(CourseMember.course_id == course_id,
                                                  CourseMember.user_id == user.id))
    if exists:
        return False
    db.add(CourseMember(course_id=course_id, user_id=user.id, role=role))
    return True


@router.get("/{course_id}/members", response_model=list[MemberOut])
def members(course_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_course_staff(db, course_id, user)
    rows = db.execute(select(User, CourseMember.role).join(CourseMember, CourseMember.user_id == User.id)
                      .where(CourseMember.course_id == course_id).order_by(CourseMember.role, User.name)).all()
    return [MemberOut(user_id=u.id, email=u.email, name=u.name, role=r) for u, r in rows]


@router.post("/{course_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_member(course_id: int, body: MemberIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_course_staff(db, course_id, user, teacher_only=body.role != "student")
    if not _add_member(db, course_id, body.email, body.name, body.role):
        raise HTTPException(status.HTTP_409_CONFLICT, "Utilizatorul face deja parte din curs")
    db.commit()
    added = db.scalar(select(User).where(User.email == body.email.lower()))
    return MemberOut(user_id=added.id, email=added.email, name=added.name, role=body.role)


@router.delete("/{course_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(course_id: int, user_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_course_staff(db, course_id, user, teacher_only=True)
    member = db.scalar(select(CourseMember).where(CourseMember.course_id == course_id,
                                                  CourseMember.user_id == user_id))
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membru inexistent")
    db.delete(member)
    db.commit()


@router.post("/{course_id}/students/import", response_model=ImportOut)
async def import_students(course_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                          user: User = Depends(current_user)):
    """CSV with columns email,name (header optional)."""
    require_course_staff(db, course_id, user)
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    added = already = 0
    errors: list[str] = []
    for line_no, row in enumerate(csv.reader(io.StringIO(text)), start=1):
        if not row or not row[0].strip() or row[0].strip().lower() == "email":
            continue
        try:
            email = str(_email.validate_python(row[0].strip()))
        except ValidationError:
            errors.append(f"linia {line_no}: email invalid {row[0]!r}")
            continue
        name = row[1].strip() if len(row) > 1 and row[1].strip() else None
        if _add_member(db, course_id, email, name, "student"):
            added += 1
        else:
            already += 1
    db.commit()
    return ImportOut(added=added, already_members=already, errors=errors)

"""Authentication and course-level permissions shared by the routers."""
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Course, CourseMember, Quiz, Result, User
from .security import read_token

COOKIE_NAME = "snapgrade_token"
STAFF_ROLES = {"teacher", "tutor"}


def _token_from(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE_NAME)


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = _token_from(request)
    user_id = read_token(token) if token else None
    return db.get(User, user_id) if user_id else None


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Autentificare necesară",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


def course_role(db: Session, course_id: int, user: User) -> str | None:
    return db.scalar(select(CourseMember.role).where(CourseMember.course_id == course_id,
                                                     CourseMember.user_id == user.id))


def require_course_staff(db: Session, course_id: int, user: User, teacher_only: bool = False) -> str:
    if db.get(Course, course_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "Cursul nu mai există (poate datele au fost resetate). Reîncarcă pagina.")
    role = course_role(db, course_id, user)
    allowed = {"teacher"} if teacher_only else STAFF_ROLES
    if role not in allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Doar profesorul cursului" if teacher_only else "Doar profesorii și tutorii cursului")
    return role


def get_quiz_for_staff(db: Session, quiz_id: int, user: User, teacher_only: bool = False) -> Quiz:
    quiz = db.get(Quiz, quiz_id)
    if quiz is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Test inexistent")
    require_course_staff(db, quiz.course_id, user, teacher_only)
    return quiz


def get_result_for(db: Session, result_id: int, user: User, staff_only: bool = False) -> tuple[Result, bool]:
    """The result and whether the caller is course staff. Students see only their own."""
    result = db.get(Result, result_id)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rezultat inexistent")
    is_staff = course_role(db, result.sheet.quiz.course_id, user) in STAFF_ROLES
    if not is_staff and (staff_only or result.sheet.student_id != user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Acces interzis")
    return result, is_staff

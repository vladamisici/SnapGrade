from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import COOKIE_NAME, current_user
from ..models import User
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue(user: User, response: Response) -> TokenOut:
    token = create_token(user.id)
    s = get_settings()
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", max_age=s.token_minutes * 60)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, response: Response, db: Session = Depends(get_db)):
    if body.role != "student" and not get_settings().open_staff_registration:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Conturile de profesor sunt create de administrator")
    email = body.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and user.password_hash:
        raise HTTPException(status.HTTP_409_CONFLICT, "Există deja un cont cu acest email")
    if user is None:
        user = User(email=email, name=body.name, role=body.role)
        db.add(user)
    # Otherwise a student imported by a teacher claims the account by setting a password.
    # The name stays the one from the teacher's list: it is what is printed on the sheets.
    user.password_hash = hash_password(body.password)
    db.commit()
    return _issue(user, response)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email sau parolă greșită")
    return _issue(user, response)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user

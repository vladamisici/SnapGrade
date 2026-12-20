from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from omr.layout import MAX_OPTIONS, MAX_QUESTIONS, MIN_OPTIONS, OPTION_LETTERS

Role = Literal["teacher", "tutor", "student"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- auth ---------------------------------------------------------------------------
class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    role: Role = "student"


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(ORM):
    id: int
    email: str
    name: str
    role: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- courses ------------------------------------------------------------------------
class CourseIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=50)


class CourseOut(ORM):
    id: int
    name: str
    code: str | None
    my_role: str | None = None


class MemberIn(BaseModel):
    email: EmailStr
    name: str | None = None
    role: Role = "student"


class MemberOut(BaseModel):
    user_id: int
    email: str
    name: str
    role: str


class ImportOut(BaseModel):
    added: int
    already_members: int
    errors: list[str]


# --- quizzes ------------------------------------------------------------------------
def _option_index(value: int | str, num_options: int | None = None) -> int:
    if isinstance(value, str):
        letter = value.strip().upper()
        if len(letter) != 1 or letter not in OPTION_LETTERS:
            raise ValueError(f"opțiune invalidă: {value!r}")
        value = OPTION_LETTERS.index(letter)
    if value < 0 or (num_options is not None and value >= num_options):
        raise ValueError(f"opțiune în afara intervalului: {value}")
    return value


class VariantIn(BaseModel):
    label: str = Field(min_length=1, max_length=10)
    # Letters ("A".."F") or 0-based indexes, one per question.
    answer_key: list[int | str]

    @field_validator("answer_key")
    @classmethod
    def normalise(cls, v: list[int | str]) -> list[int]:
        return [_option_index(x) for x in v]


class AnswerKeyIn(BaseModel):
    answer_key: list[int | str]

    @field_validator("answer_key")
    @classmethod
    def normalise(cls, v: list[int | str]) -> list[int]:
        return [_option_index(x) for x in v]


class QuizIn(BaseModel):
    course_id: int
    title: str = Field(min_length=1, max_length=200)
    num_questions: int = Field(ge=1, le=MAX_QUESTIONS)
    num_options: int = Field(ge=MIN_OPTIONS, le=MAX_OPTIONS)
    weights: list[float] | None = None
    variants: list[VariantIn] = []


class VariantOut(ORM):
    id: int
    label: str
    answer_key: list[int]


class QuizOut(ORM):
    id: int
    course_id: int
    title: str
    num_questions: int
    num_options: int
    weights: list[float] | None
    variants: list[VariantOut]
    created_at: datetime


class SheetsIn(BaseModel):
    # round_robin: variants alternate down the student list; single: everyone gets `variant_id`.
    mode: Literal["round_robin", "single"] = "round_robin"
    variant_id: int | None = None


class SheetOut(BaseModel):
    id: int
    code: str
    student_id: int
    student_name: str
    variant: str


# --- scans and results --------------------------------------------------------------
class BatchOut(ORM):
    id: int
    quiz_id: int
    filename: str
    status: str
    page_count: int
    processed_pages: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class PageOut(ORM):
    id: int
    batch_id: int
    page_index: int
    status: str
    reject_reason: str | None
    sheet_id: int | None


class BatchDetailOut(BatchOut):
    pages: list[PageOut]


class AnswerOut(BaseModel):
    question: int
    detected: int | None
    answer: int | None
    status: str
    confidence: float
    needs_review: bool
    correct: bool
    fills: list[float]
    reviewed_by: int | None = None


class ResultOut(BaseModel):
    id: int
    quiz_id: int
    quiz_title: str
    student_id: int
    student_name: str
    student_email: str
    variant: str
    sheet_code: str
    num_questions: int
    num_options: int
    avg_confidence: float
    score: float
    max_score: float
    grade: float
    status: str
    answers: list[AnswerOut] | None = None
    answer_key: list[int] | None = None


class ReviewItem(BaseModel):
    result_id: int
    student_name: str
    variant: str
    question: int
    status: str
    detected: int | None
    confidence: float
    fills: list[float]
    crop_url: str


class ReviewIn(BaseModel):
    question: int = Field(ge=0)
    answer: int | str | None  # None = no answer counted

    @field_validator("answer")
    @classmethod
    def normalise(cls, v):
        return None if v is None else _option_index(v)


class AppealIn(BaseModel):
    question: int = Field(ge=0)
    message: str = Field(min_length=1, max_length=2000)


class AppealResolveIn(BaseModel):
    accept: bool
    response: str = Field(default="", max_length=2000)
    # When accepting, the answer to record for this student (letter or index); omit to keep it.
    answer: int | str | None = None

    @field_validator("answer")
    @classmethod
    def normalise(cls, v):
        return None if v is None else _option_index(v)


class AppealOut(BaseModel):
    id: int
    result_id: int
    student_name: str
    question: int
    message: str
    status: str
    response: str | None
    created_at: datetime
    resolved_at: datetime | None


class QuestionStat(BaseModel):
    question: int
    correct_rate: float
    blank_rate: float


class StatsOut(BaseModel):
    count: int
    graded: int
    needs_review: int
    mean_grade: float | None
    median_grade: float | None
    min_grade: float | None
    max_grade: float | None
    distribution: dict[str, int]  # grade bucket "1".."10" -> count
    questions: list[QuestionStat]
    ranking: list[dict]

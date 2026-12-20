from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# JSONB on PostgreSQL (queryable), plain JSON elsewhere.
JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="student")  # teacher | tutor | student
    # Null for students imported by a teacher who have not set a password yet.
    password_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Course(Base):
    __tablename__ = "courses"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    members: Mapped[list[CourseMember]] = relationship(back_populates="course", cascade="all, delete-orphan")


class CourseMember(Base):
    __tablename__ = "course_members"
    __table_args__ = (UniqueConstraint("course_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # teacher | tutor | student
    course: Mapped[Course] = relationship(back_populates="members")
    user: Mapped[User] = relationship()


class Quiz(Base):
    __tablename__ = "quizzes"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    num_questions: Mapped[int] = mapped_column(Integer)
    num_options: Mapped[int] = mapped_column(Integer)
    # Points per question; null means 1 point each.
    weights: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    course: Mapped[Course] = relationship()
    variants: Mapped[list[Variant]] = relationship(back_populates="quiz", cascade="all, delete-orphan",
                                                   order_by="Variant.label")


class Variant(Base):
    __tablename__ = "variants"
    __table_args__ = (UniqueConstraint("quiz_id", "label"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    quiz_id: Mapped[int] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(10))
    answer_key: Mapped[list] = mapped_column(JSONType)  # correct option index per question
    quiz: Mapped[Quiz] = relationship(back_populates="variants")


class Sheet(Base):
    """One printed answer sheet: a student, a variant, and the code in its QR."""
    __tablename__ = "sheets"
    __table_args__ = (UniqueConstraint("quiz_id", "student_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    quiz_id: Mapped[int] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), index=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    quiz: Mapped[Quiz] = relationship()
    variant: Mapped[Variant] = relationship()
    student: Mapped[User] = relationship()


class ScanBatch(Base):
    """One uploaded PDF from the scanner."""
    __tablename__ = "scan_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    quiz_id: Mapped[int] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), index=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(255))
    file_path: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|processing|done|failed
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    processed_pages: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pages: Mapped[list[ScanPage]] = relationship(back_populates="batch", cascade="all, delete-orphan",
                                                 order_by="ScanPage.page_index")


class ScanPage(Base):
    __tablename__ = "scan_pages"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("scan_batches.id", ondelete="CASCADE"), index=True)
    page_index: Mapped[int] = mapped_column(Integer)
    image_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    aligned: Mapped[bool] = mapped_column(default=False)  # image is the registered sheet
    sheet_id: Mapped[int | None] = mapped_column(ForeignKey("sheets.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20))  # graded | needs_review | rejected
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reading: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # raw OMR output
    batch: Mapped[ScanBatch] = relationship(back_populates="pages")


class Result(Base):
    __tablename__ = "results"
    id: Mapped[int] = mapped_column(primary_key=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey("sheets.id", ondelete="CASCADE"), unique=True)
    scan_page_id: Mapped[int | None] = mapped_column(ForeignKey("scan_pages.id", ondelete="SET NULL"), nullable=True)
    # Per question: detected, answer (current), status, confidence, needs_review, fills, correct, reviewed_by
    answers: Mapped[list] = mapped_column(JSONType)
    score: Mapped[float] = mapped_column(Float, default=0)
    max_score: Mapped[float] = mapped_column(Float, default=0)
    grade: Mapped[float] = mapped_column(Float, default=1)
    status: Mapped[str] = mapped_column(String(20))  # graded | needs_review
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    sheet: Mapped[Sheet] = relationship()


class Appeal(Base):
    __tablename__ = "appeals"
    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(ForeignKey("results.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    question: Mapped[int] = mapped_column(Integer)  # 0-based
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | accepted | rejected
    response: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result: Mapped[Result] = relationship()

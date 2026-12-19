import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import CONTENT_STATUSES, QUESTION_TYPES, Base, CreatedMixin, IdMixin, TimestampMixin


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Quiz(IdMixin, TimestampMixin, Base):
    __tablename__ = "quizzes"
    __table_args__ = (CheckConstraint(_in("status", CONTENT_STATUSES), name="status_valid"),)

    course_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("courses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    lesson_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("lessons.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    time_limit_seconds: Mapped[int | None] = mapped_column(Integer)
    max_attempts: Mapped[int | None] = mapped_column(Integer)  # NULL = unlimited
    pass_score: Mapped[int] = mapped_column(Integer, default=70, nullable=False)  # percent
    # When false, results show explanations but not which options were correct (stops retake memorizing).
    show_answers: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)

    questions: Mapped[list["Question"]] = relationship(
        back_populates="quiz", order_by="Question.sort_order", cascade="all, delete-orphan"
    )


class Question(IdMixin, CreatedMixin, Base):
    __tablename__ = "questions"
    __table_args__ = (CheckConstraint(_in("type", QUESTION_TYPES), name="type_valid"),)

    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("quizzes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)
    points: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # For fill_blank: {"answers": ["x"], "case_sensitive": false, "trim": true}
    accepted_answers: Mapped[dict | None] = mapped_column(JSONB)

    quiz: Mapped[Quiz] = relationship(back_populates="questions")
    options: Mapped[list["AnswerOption"]] = relationship(
        back_populates="question", order_by="AnswerOption.sort_order", cascade="all, delete-orphan"
    )


class AnswerOption(IdMixin, Base):
    __tablename__ = "answer_options"

    question_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("questions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    question: Mapped[Question] = relationship(back_populates="options")


class QuizAttempt(IdMixin, Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (Index("ix_quiz_attempts_user_quiz", "user_id", "quiz_id"),)

    quiz_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    answers: Mapped[dict | None] = mapped_column(JSONB)
    score: Mapped[int | None] = mapped_column(Integer)
    max_score: Mapped[int | None] = mapped_column(Integer)
    passed: Mapped[bool | None] = mapped_column(Boolean)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Exercise(IdMixin, TimestampMixin, Base):
    """Coding exercise (Release 2)."""

    __tablename__ = "exercises"
    __table_args__ = (CheckConstraint(_in("status", CONTENT_STATUSES), name="status_valid"),)

    lesson_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("lessons.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(20), nullable=False)
    starter_code: Mapped[str] = mapped_column(Text, default="", nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), default="easy", nullable=False)
    hints: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # ordered list of strings
    time_limit_seconds: Mapped[float] = mapped_column(Float, default=2.0, nullable=False)
    memory_limit_mb: Mapped[int] = mapped_column(Integer, default=256, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)


class HintProgress(IdMixin, TimestampMixin, Base):
    """How many of an exercise's hints a student has opened."""

    __tablename__ = "hint_progress"
    __table_args__ = (UniqueConstraint("user_id", "exercise_id", name="uq_hint_progress_user_exercise"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("exercises.id", ondelete="CASCADE"), index=True, nullable=False
    )
    revealed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class TestCase(IdMixin, CreatedMixin, Base):
    __tablename__ = "test_cases"
    __test__ = False  # not a pytest class

    exercise_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("exercises.id", ondelete="CASCADE"), index=True, nullable=False
    )
    input: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expected_output: Mapped[str] = mapped_column(Text, nullable=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    points: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

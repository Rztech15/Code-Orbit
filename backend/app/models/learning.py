import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import CONTENT_STATUSES, LEVELS, Base, CreatedMixin, IdMixin, TimestampMixin


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _ordered(parent: str, name: str) -> UniqueConstraint:
    # Deferred so a reorder can swap positions inside one transaction.
    return UniqueConstraint(parent, "sort_order", name=name, deferrable=True, initially="DEFERRED")


class LearningPath(IdMixin, TimestampMixin, Base):
    __tablename__ = "learning_paths"
    __table_args__ = (CheckConstraint(_in("status", CONTENT_STATUSES), name="status_valid"),)

    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)

    courses: Mapped[list["Course"]] = relationship(back_populates="learning_path")


class Course(IdMixin, TimestampMixin, Base):
    __tablename__ = "courses"
    __table_args__ = (
        CheckConstraint(_in("status", CONTENT_STATUSES), name="status_valid"),
        CheckConstraint(_in("level", LEVELS), name="level_valid"),
    )

    learning_path_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("learning_paths.id", ondelete="SET NULL"), index=True
    )
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    level: Mapped[str] = mapped_column(String(20), default="beginner", nullable=False)
    is_free: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    learning_path: Mapped[LearningPath | None] = relationship(back_populates="courses")
    modules: Mapped[list["Module"]] = relationship(back_populates="course", order_by="Module.sort_order")


class CourseInstructor(CreatedMixin, Base):
    """Which instructors may edit which course (instructor scoping)."""

    __tablename__ = "course_instructors"

    course_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Module(IdMixin, TimestampMixin, Base):
    __tablename__ = "modules"
    __table_args__ = (
        CheckConstraint(_in("status", CONTENT_STATUSES), name="status_valid"),
        _ordered("course_id", "uq_modules_course_order"),
    )

    course_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("courses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)

    course: Mapped[Course] = relationship(back_populates="modules")
    chapters: Mapped[list["Chapter"]] = relationship(back_populates="module", order_by="Chapter.sort_order")


class Chapter(IdMixin, TimestampMixin, Base):
    __tablename__ = "chapters"
    __table_args__ = (
        CheckConstraint(_in("status", CONTENT_STATUSES), name="status_valid"),
        _ordered("module_id", "uq_chapters_module_order"),
    )

    module_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("modules.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)

    module: Mapped[Module] = relationship(back_populates="chapters")
    lessons: Mapped[list["Lesson"]] = relationship(back_populates="chapter", order_by="Lesson.sort_order")


class Lesson(IdMixin, TimestampMixin, Base):
    __tablename__ = "lessons"
    __table_args__ = (
        CheckConstraint(_in("status", CONTENT_STATUSES), name="status_valid"),
        _ordered("chapter_id", "uq_lessons_chapter_order"),
        UniqueConstraint("chapter_id", "slug", name="uq_lessons_chapter_slug"),
        Index("ix_lessons_search", "search_vector", postgresql_using="gin"),
    )

    chapter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("chapters.id", ondelete="CASCADE"), index=True, nullable=False
    )
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content_md: Mapped[str] = mapped_column(Text, default="", nullable=False)
    estimated_minutes: Mapped[int | None] = mapped_column(Integer)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    # Full-text index for the learning assistant, kept in sync by the database.
    search_vector = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content_md, ''))", persisted=True),
    )

    chapter: Mapped[Chapter] = relationship(back_populates="lessons")
    resources: Mapped[list["LessonResource"]] = relationship(cascade="all, delete-orphan")
    examples: Mapped[list["Example"]] = relationship(cascade="all, delete-orphan", order_by="Example.sort_order")


class LessonResource(IdMixin, CreatedMixin, Base):
    __tablename__ = "lesson_resources"

    lesson_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("lessons.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="link", nullable=False)
    url: Mapped[str] = mapped_column(String(1000), nullable=False)


class Example(IdMixin, CreatedMixin, Base):
    __tablename__ = "examples"

    lesson_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("lessons.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    language: Mapped[str] = mapped_column(String(20), nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

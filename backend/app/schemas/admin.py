import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Level = Literal["beginner", "intermediate", "advanced"]
Status = Literal["draft", "published", "archived"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- learning paths ----
class PathIn(_In):
    slug: str = Field(min_length=2, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    sort_order: int = 0


class PathPatch(_In):
    slug: str | None = Field(default=None, min_length=2, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    sort_order: int | None = None


class PathAdmin(_Out):
    id: uuid.UUID
    slug: str
    title: str
    description: str | None
    sort_order: int
    status: str


# ---- courses ----
class CourseIn(_In):
    slug: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    level: Level = "beginner"
    is_free: bool = False
    learning_path_id: uuid.UUID | None = None


class CoursePatch(_In):
    slug: str | None = Field(default=None, min_length=2, max_length=120)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    level: Level | None = None
    is_free: bool | None = None
    learning_path_id: uuid.UUID | None = None


class CourseAdmin(_Out):
    id: uuid.UUID
    slug: str
    title: str
    description: str | None
    level: str
    is_free: bool
    status: str
    current_version: int
    learning_path_id: uuid.UUID | None


class InstructorIn(_In):
    user_id: uuid.UUID


# ---- modules, chapters, lessons ----
class ModuleIn(_In):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None


class ModulePatch(_In):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None


class ModuleAdmin(_Out):
    id: uuid.UUID
    course_id: uuid.UUID
    title: str
    description: str | None
    sort_order: int
    status: str


class ChapterIn(_In):
    title: str = Field(min_length=1, max_length=200)


class ChapterAdmin(_Out):
    id: uuid.UUID
    module_id: uuid.UUID
    title: str
    sort_order: int
    status: str


class LessonIn(_In):
    slug: str | None = Field(default=None, min_length=2, max_length=120)  # made from the title when omitted
    title: str = Field(min_length=1, max_length=200)
    content_md: str = ""
    estimated_minutes: int | None = Field(default=None, ge=1, le=600)


class LessonPatch(_In):
    slug: str | None = Field(default=None, min_length=2, max_length=120)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content_md: str | None = None
    estimated_minutes: int | None = Field(default=None, ge=1, le=600)


class LessonAdmin(_Out):
    id: uuid.UUID
    chapter_id: uuid.UUID
    slug: str
    title: str
    content_md: str
    estimated_minutes: int | None
    sort_order: int
    status: str


class ReorderIn(_In):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class TreeLesson(_Out):
    id: uuid.UUID
    title: str
    status: str


class TreeChapter(_Out):
    id: uuid.UUID
    title: str
    status: str
    lessons: list[TreeLesson]


class TreeModule(_Out):
    id: uuid.UUID
    title: str
    status: str
    chapters: list[TreeChapter]


class CourseTree(_Out):
    course: CourseAdmin
    modules: list[TreeModule]


class PublishOut(BaseModel):
    id: uuid.UUID
    status: str
    version: int | None = None


class VersionOut(_Out):
    version: int
    created_by: uuid.UUID | None
    created_at: datetime


# ---- knowledge base ----
class FaqIn(_In):
    question: str = Field(min_length=3, max_length=500)
    answer: str = Field(min_length=1, max_length=5000)
    tags: list[str] | None = Field(default=None, max_length=20)


class FaqPatch(_In):
    question: str | None = Field(default=None, min_length=3, max_length=500)
    answer: str | None = Field(default=None, min_length=1, max_length=5000)
    tags: list[str] | None = Field(default=None, max_length=20)


class FaqAdmin(_Out):
    id: uuid.UUID
    question: str
    answer: str
    tags: list[str] | None
    status: str


class ArticleIn(_In):
    title: str = Field(min_length=1, max_length=200)
    body_md: str = Field(min_length=1, max_length=50000)
    tags: list[str] | None = Field(default=None, max_length=20)
    lesson_id: uuid.UUID | None = None


class ArticlePatch(_In):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body_md: str | None = Field(default=None, min_length=1, max_length=50000)
    tags: list[str] | None = Field(default=None, max_length=20)
    lesson_id: uuid.UUID | None = None


class ArticleAdmin(_Out):
    id: uuid.UUID
    title: str
    body_md: str
    tags: list[str] | None
    lesson_id: uuid.UUID | None
    status: str


# ---- users ----
class UserAdmin(_Out):
    id: uuid.UUID
    email: str
    display_name: str
    is_active: bool
    email_verified: bool
    roles: list[str]
    created_at: datetime
    last_login_at: datetime | None


class UserPage(BaseModel):
    items: list[UserAdmin]
    page: int
    page_size: int
    total: int


class UserPatch(_In):
    roles: list[str] | None = Field(default=None, max_length=10)
    is_active: bool | None = None


# ---- audit and reports ----
class AuditOut(_Out):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: str | None
    diff: dict | None
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditOut]
    page: int
    page_size: int


class Overview(BaseModel):
    """Counts read straight from the database. Nothing is estimated."""

    users: int
    active_users: int
    enrollments: int
    published_courses: int
    published_lessons: int
    lesson_completions: int
    quiz_attempts: int
    code_submissions: int
    unanswered_questions: int

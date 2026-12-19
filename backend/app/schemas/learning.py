import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PathOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    title: str
    description: str | None


class CourseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    title: str
    description: str | None
    level: str
    is_free: bool


class CoursePage(BaseModel):
    items: list[CourseOut]
    page: int
    page_size: int
    total: int


class OutlineLesson(BaseModel):
    id: uuid.UUID
    title: str
    slug: str
    estimated_minutes: int | None


class OutlineChapter(BaseModel):
    id: uuid.UUID
    title: str
    lessons: list[OutlineLesson]


class OutlineModule(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    chapters: list[OutlineChapter]


class OutlineQuiz(BaseModel):
    id: uuid.UUID
    title: str
    lesson_id: uuid.UUID | None


class CourseDetailOut(CourseOut):
    modules: list[OutlineModule]
    quizzes: list[OutlineQuiz] = []  # published quizzes only


class ProgressOut(BaseModel):
    total_lessons: int
    completed_lessons: int
    percent: int
    resume_lesson_id: uuid.UUID | None


class EnrollmentOut(ProgressOut):
    course_id: uuid.UUID
    slug: str
    title: str
    level: str
    enrolled_at: datetime
    completed_at: datetime | None


class ExampleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    language: str
    code: str
    explanation: str | None


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    kind: str
    url: str


class LessonOut(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    title: str
    content_md: str
    estimated_minutes: int | None
    examples: list[ExampleOut]
    resources: list[ResourceOut]
    previous_lesson_id: uuid.UUID | None
    next_lesson_id: uuid.UUID | None
    completed: bool
    bookmarked: bool
    last_position: int | None


class PositionIn(BaseModel):
    position: int = Field(ge=0, le=10_000_000)


class BookmarkOut(BaseModel):
    lesson_id: uuid.UUID
    lesson_title: str
    course_slug: str
    course_title: str


class QuizSummaryOut(BaseModel):
    attempts: int
    passed: int
    average_percent: int | None  # null until the first attempt


class DashboardOut(BaseModel):
    enrollments: list[EnrollmentOut]
    completed_lessons_total: int
    streak_days: int
    quiz_summary: QuizSummaryOut

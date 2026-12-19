import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

QuestionType = Literal["single", "multiple", "true_false", "fill_blank"]
Difficulty = Literal["easy", "medium", "hard"]
Language = Literal["python", "cpp", "javascript"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- quizzes ----
class QuizIn(_In):
    title: str = Field(min_length=1, max_length=200)
    lesson_id: uuid.UUID | None = None
    time_limit_seconds: int | None = Field(default=None, ge=10, le=14400)
    max_attempts: int | None = Field(default=None, ge=1, le=100)
    pass_score: int = Field(default=70, ge=1, le=100)
    show_answers: bool = True


class QuizPatch(_In):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    lesson_id: uuid.UUID | None = None
    time_limit_seconds: int | None = Field(default=None, ge=10, le=14400)
    max_attempts: int | None = Field(default=None, ge=1, le=100)
    pass_score: int | None = Field(default=None, ge=1, le=100)
    show_answers: bool | None = None


class QuizAdmin(_Out):
    id: uuid.UUID
    course_id: uuid.UUID
    lesson_id: uuid.UUID | None
    title: str
    time_limit_seconds: int | None
    max_attempts: int | None
    pass_score: int
    show_answers: bool
    status: str


class OptionIn(_In):
    text: str = Field(max_length=1000)
    is_correct: bool = False


class FillAnswers(_In):
    answers: list[str] = Field(min_length=1, max_length=20)
    case_sensitive: bool = False
    trim: bool = True


class QuestionIn(_In):
    type: QuestionType
    prompt: str = Field(min_length=1, max_length=5000)
    explanation: str | None = Field(default=None, max_length=5000)
    points: int = Field(default=1, ge=1, le=100)
    options: list[OptionIn] = Field(default_factory=list, max_length=12)
    accepted_answers: FillAnswers | None = None


class QuestionPatch(_In):
    """Only the fields sent change. Sending `options` replaces the whole option list."""

    type: QuestionType | None = None
    prompt: str | None = Field(default=None, min_length=1, max_length=5000)
    explanation: str | None = Field(default=None, max_length=5000)
    points: int | None = Field(default=None, ge=1, le=100)
    options: list[OptionIn] | None = Field(default=None, max_length=12)
    accepted_answers: FillAnswers | None = None


class OptionAdmin(_Out):
    id: uuid.UUID
    text: str
    is_correct: bool


class QuestionAdmin(_Out):
    id: uuid.UUID
    type: str
    prompt: str
    explanation: str | None
    points: int
    sort_order: int
    options: list[OptionAdmin]
    accepted_answers: dict | None


class QuizFull(BaseModel):
    quiz: QuizAdmin
    questions: list[QuestionAdmin]
    has_attempts: bool


# ---- exercises ----
class ExerciseIn(_In):
    title: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=20000)
    language: Language
    starter_code: str = Field(default="", max_length=64 * 1024)
    difficulty: Difficulty = "easy"
    hints: list[str] = Field(default_factory=list)
    time_limit_seconds: float = Field(default=2.0, ge=0.5, le=10)
    memory_limit_mb: int = Field(default=256, ge=32, le=512)


class ExercisePatch(_In):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    prompt: str | None = Field(default=None, min_length=1, max_length=20000)
    language: Language | None = None
    starter_code: str | None = Field(default=None, max_length=64 * 1024)
    difficulty: Difficulty | None = None
    hints: list[str] | None = None
    time_limit_seconds: float | None = Field(default=None, ge=0.5, le=10)
    memory_limit_mb: int | None = Field(default=None, ge=32, le=512)


class ExerciseAdmin(_Out):
    id: uuid.UUID
    lesson_id: uuid.UUID | None
    title: str
    prompt: str
    language: str
    starter_code: str
    difficulty: str
    hints: list[str]
    time_limit_seconds: float
    memory_limit_mb: int
    status: str


class TestCaseIn(_In):
    __test__ = False
    input: str = ""
    expected_output: str
    is_hidden: bool = False
    points: int = Field(default=1, ge=1, le=100)


class TestCaseAdmin(_Out):
    __test__ = False
    id: uuid.UUID
    input: str
    expected_output: str
    is_hidden: bool
    points: int

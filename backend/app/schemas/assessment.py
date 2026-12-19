import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class QuizInfoOut(BaseModel):
    id: uuid.UUID
    title: str
    question_count: int
    time_limit_seconds: int | None
    max_attempts: int | None
    attempts_used: int
    attempts_left: int | None
    pass_percent: int
    best_percent: int | None


class OptionOut(BaseModel):
    id: uuid.UUID
    text: str  # never includes is_correct


class QuestionOut(BaseModel):
    id: uuid.UUID
    type: str
    prompt: str
    points: int
    options: list[OptionOut]  # empty for fill_blank


class AttemptStartOut(BaseModel):
    attempt_id: uuid.UUID
    quiz_id: uuid.UUID
    started_at: datetime
    deadline: datetime | None
    questions: list[QuestionOut]


class SubmitIn(BaseModel):
    # question id -> list of option ids (choice) or text (fill in the blank)
    answers: dict[str, list[str] | str] = Field(default_factory=dict, max_length=300)


class QuestionResultOut(BaseModel):
    question_id: uuid.UUID
    prompt: str
    correct: bool
    points_earned: int
    points: int
    explanation: str | None
    your_answer: list[str] | str | None
    correct_option_ids: list[uuid.UUID] | None  # hidden when the quiz sets show_answers = false
    accepted_answers: list[str] | None


class ResultOut(BaseModel):
    attempt_id: uuid.UUID
    quiz_id: uuid.UUID
    quiz_title: str
    score: int
    max_score: int
    percent: int
    passed: bool
    pass_percent: int
    submitted_at: datetime | None
    expired: bool
    attempts_left: int | None
    questions: list[QuestionResultOut]


class HistoryItemOut(BaseModel):
    attempt_id: uuid.UUID
    quiz_id: uuid.UUID
    quiz_title: str
    score: int
    max_score: int
    percent: int
    passed: bool
    submitted_at: datetime | None


class QuizSummaryOut(BaseModel):
    attempts: int
    passed: int
    average_percent: int | None

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class SubmitCodeIn(BaseModel):
    # Language is taken from the exercise for graded submissions; it is only used for ad-hoc runs.
    language: str = Field(default="python", max_length=20)
    source: str = Field(max_length=200_000)  # byte limit is enforced precisely in the service
    stdin: str = Field(default="", max_length=200_000)


class SampleTestOut(BaseModel):
    input: str
    expected_output: str


class ExerciseOut(BaseModel):
    id: uuid.UUID
    title: str
    prompt: str
    language: str
    starter_code: str
    difficulty: str
    sample_tests: list[SampleTestOut]
    hidden_test_count: int


class SubmissionAcceptedOut(BaseModel):
    id: uuid.UUID
    status: str


class TestResultOut(BaseModel):
    __test__ = False

    verdict: str
    points_earned: int
    points: int
    hidden: bool
    # Present only for visible tests.
    input: str | None = None
    expected_output: str | None = None
    your_output: str | None = None
    error_output: str | None = None


class SubmissionOut(BaseModel):
    id: uuid.UUID
    exercise_id: uuid.UUID | None
    language: str
    status: str  # queued | running | completed | failed
    verdict: str | None
    score: int | None
    max_score: int | None
    created_at: datetime
    duration_ms: int | None
    stdout: str | None  # ad-hoc runs only
    stderr: str | None
    tests: list[TestResultOut] | None  # graded runs only


class SubmissionListItemOut(BaseModel):
    id: uuid.UUID
    status: str
    verdict: str | None
    score: int | None
    max_score: int | None
    language: str
    created_at: datetime

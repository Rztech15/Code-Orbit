import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["python", "cpp", "web", "general"]
Difficulty = Literal["beginner", "intermediate", "advanced"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- students ----
class ProjectOut(_Out):
    id: uuid.UUID
    slug: str
    title: str
    category: str
    difficulty: str


class SubmissionOut(_Out):
    id: uuid.UUID
    project_id: uuid.UUID
    repo_or_file_url: str
    status: str
    feedback: str | None
    created_at: datetime
    reviewed_at: datetime | None


class ProjectDetail(ProjectOut):
    requirements_md: str
    criteria: list[str]
    my_submissions: list[SubmissionOut]
    can_submit: bool
    cannot_submit_reason: str | None


class SubmitIn(_In):
    url: str = Field(max_length=2000)


class MySubmissionOut(SubmissionOut):
    project_title: str


class EligibilityOut(BaseModel):
    eligible: bool
    reasons: list[str]
    total_lessons: int
    completed_lessons: int
    quizzes_total: int
    quizzes_passed: int
    certificate_code: str | None


class CertificateOut(BaseModel):
    id: uuid.UUID
    code: str
    course_title: str
    course_slug: str
    holder_name: str
    issued_at: datetime
    revoked: bool


class VerifyOut(BaseModel):
    """What the public sees when checking a code. No email or account details."""

    valid: bool
    holder_name: str
    course_title: str
    issued_at: datetime
    revoked_at: datetime | None


# ---- admin ----
class ProjectIn(_In):
    slug: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    category: Category
    difficulty: Difficulty
    requirements_md: str = Field(default="", max_length=50000)
    criteria: list[str] = Field(default_factory=list)


class ProjectPatch(_In):
    slug: str | None = Field(default=None, min_length=2, max_length=120)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    category: Category | None = None
    difficulty: Difficulty | None = None
    requirements_md: str | None = Field(default=None, max_length=50000)
    criteria: list[str] | None = None


class ProjectAdmin(ProjectOut):
    requirements_md: str
    criteria: list[str]
    status: str


class ReviewIn(_In):
    outcome: Literal["approved", "changes_requested"]
    feedback: str | None = Field(default=None, max_length=6000)


class AdminSubmissionOut(SubmissionOut):
    project_title: str
    student_name: str


class AdminCertificateOut(CertificateOut):
    revoked_at: datetime | None
    user_id: uuid.UUID


class RevokeIn(_In):
    reason: str | None = Field(default=None, max_length=500)

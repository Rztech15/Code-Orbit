import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AskIn(BaseModel):
    question: str = Field(max_length=2000)  # real length rule is in the service (500 after trimming)
    conversation_id: uuid.UUID | None = None


class SourceOut(BaseModel):
    type: str  # faq | article | lesson
    id: uuid.UUID
    title: str
    lesson_id: uuid.UUID | None
    course_slug: str | None
    excerpt: str | None


class AskOut(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    answered: bool
    # faq | articles | lessons | related | none. Replies are retrieved content in fixed templates, not generated text.
    kind: str
    reply: str
    sources: list[SourceOut]
    remaining_today: int


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    created_at: datetime


class HintOut(BaseModel):
    hint: str | None  # null when there are no more hints
    number: int
    total: int
    has_more: bool


class UnansweredOut(BaseModel):
    question: str
    times_asked: int
    last_asked_at: datetime

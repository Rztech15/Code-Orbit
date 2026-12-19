import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.db import get_db
from app.models.identity import Profile
from app.schemas.assistant import (
    AskIn,
    AskOut,
    ConversationOut,
    HintOut,
    MessageOut,
    UnansweredOut,
)
from app.services import assistant as svc

router = APIRouter(tags=["assistant"])


@router.post("/assistant/ask", response_model=AskOut)
def ask(body: AskIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.ask(db, user, body.question, body.conversation_id)


@router.get("/me/conversations", response_model=list[ConversationOut])
def conversations(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.list_conversations(db, user)


@router.get("/me/conversations/{conversation_id}", response_model=list[MessageOut])
def conversation_messages(
    conversation_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)
):
    return svc.get_conversation_messages(db, user, conversation_id)


@router.post("/exercises/{exercise_id}/hints/next", response_model=HintOut)
def next_hint(exercise_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    """Reveals the next hint for an exercise, in the order staff wrote them."""
    return svc.next_exercise_hint(db, user, exercise_id)


@router.get("/admin/assistant/unanswered", response_model=list[UnansweredOut])
def unanswered(_: Profile = Depends(require_admin), db: Session = Depends(get_db)):
    return svc.unanswered_questions(db)

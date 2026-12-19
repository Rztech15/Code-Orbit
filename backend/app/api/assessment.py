import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.identity import Profile
from app.schemas.assessment import (
    AttemptStartOut,
    HistoryItemOut,
    OptionOut,
    QuestionOut,
    QuizInfoOut,
    ResultOut,
    SubmitIn,
)
from app.services import assessment as svc
from app.services import assessment_logic as logic

router = APIRouter(tags=["assessment"])


@router.get("/quizzes/{quiz_id}", response_model=QuizInfoOut)
def quiz_info(quiz_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.quiz_info(db, user, quiz_id)


@router.post("/quizzes/{quiz_id}/attempts", response_model=AttemptStartOut, status_code=201)
def start_attempt(quiz_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz, attempt = svc.start_attempt(db, user, quiz_id)
    return AttemptStartOut(
        attempt_id=attempt.id,
        quiz_id=quiz.id,
        started_at=attempt.started_at,
        deadline=logic.attempt_deadline(attempt.started_at, quiz.time_limit_seconds),
        # Built field by field so correct flags and explanations can never leak before submission.
        questions=[
            QuestionOut(
                id=q.id,
                type=q.type,
                prompt=q.prompt,
                points=q.points,
                options=[OptionOut(id=o.id, text=o.text) for o in q.options] if q.type != "fill_blank" else [],
            )
            for q in quiz.questions
        ],
    )


@router.post("/attempts/{attempt_id}/submit", response_model=ResultOut)
def submit_attempt(
    attempt_id: uuid.UUID, body: SubmitIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)
):
    return svc.submit_attempt(db, user, attempt_id, body.answers)


@router.get("/attempts/{attempt_id}", response_model=ResultOut)
def attempt_result(attempt_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.get_attempt_result(db, user, attempt_id)


@router.get("/me/quiz-history", response_model=list[HistoryItemOut])
def quiz_history(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.quiz_history(db, user)

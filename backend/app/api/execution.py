import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.identity import Profile
from app.schemas.execution import (
    ExerciseOut,
    SubmissionAcceptedOut,
    SubmissionListItemOut,
    SubmissionOut,
    SubmitCodeIn,
)
from app.services import execution as svc

router = APIRouter(tags=["coding"])


@router.get("/exercises/{exercise_id}", response_model=ExerciseOut)
def exercise(exercise_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.exercise_view(db, user, exercise_id)


@router.post("/exercises/{exercise_id}/submissions", response_model=SubmissionAcceptedOut, status_code=202)
def submit_to_exercise(
    exercise_id: uuid.UUID, body: SubmitCodeIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)
):
    s = svc.create_submission(db, user, language=body.language, source=body.source, exercise_id=exercise_id)
    return SubmissionAcceptedOut(id=s.id, status=s.status)


@router.get("/exercises/{exercise_id}/submissions", response_model=list[SubmissionListItemOut])
def my_submissions(exercise_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.list_submissions(db, user, exercise_id)


@router.post("/run", response_model=SubmissionAcceptedOut, status_code=202)
def run_code(body: SubmitCodeIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    """Run code once with the given input. No grading. Shares the same rate limits as graded submissions."""
    s = svc.create_submission(db, user, language=body.language, source=body.source, stdin=body.stdin)
    return SubmissionAcceptedOut(id=s.id, status=s.status)


@router.get("/submissions/{submission_id}", response_model=SubmissionOut)
def submission(submission_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    """Poll this until status is completed or failed."""
    return svc.submission_view(db, user, submission_id)

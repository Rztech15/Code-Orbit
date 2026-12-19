"""Quiz, question, exercise and test-case authoring. Staff only; instructors reach assigned courses only."""

import uuid

from fastapi import APIRouter, Depends, Response

from app.api.admin import staff_ctx
from app.schemas import admin as s
from app.schemas import admin_assessment as a
from app.services import admin_assessment as svc
from app.services.admin import Ctx

router = APIRouter(prefix="/admin", tags=["admin"])


def _question_data(body: a.QuestionIn) -> dict:
    data = body.model_dump()
    data["options"] = [dict(o) for o in data["options"]]
    return data


# ---- quizzes ----
@router.get("/courses/{course_id}/quizzes", response_model=list[a.QuizAdmin])
def quizzes(course_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.list_quizzes(ctx, course_id)


@router.post("/courses/{course_id}/quizzes", response_model=a.QuizAdmin, status_code=201)
def create_quiz(course_id: uuid.UUID, body: a.QuizIn, ctx: Ctx = Depends(staff_ctx)):
    return svc.create_quiz(ctx, course_id, body.model_dump())


@router.get("/quizzes/{quiz_id}", response_model=a.QuizFull)
def get_quiz(quiz_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.get_quiz_full(ctx, quiz_id)


@router.patch("/quizzes/{quiz_id}", response_model=a.QuizAdmin)
def update_quiz(quiz_id: uuid.UUID, body: a.QuizPatch, ctx: Ctx = Depends(staff_ctx)):
    return svc.update_quiz(ctx, quiz_id, body.model_dump(exclude_unset=True))


@router.post("/quizzes/{quiz_id}/publish", response_model=s.PublishOut)
def publish_quiz(quiz_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.set_quiz_status(ctx, quiz_id, True)


@router.post("/quizzes/{quiz_id}/unpublish", response_model=s.PublishOut)
def unpublish_quiz(quiz_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.set_quiz_status(ctx, quiz_id, False)


@router.delete("/quizzes/{quiz_id}", status_code=204)
def delete_quiz(quiz_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    svc.delete_quiz(ctx, quiz_id)
    return Response(status_code=204)


# ---- questions ----
@router.post("/quizzes/{quiz_id}/questions", response_model=a.QuestionAdmin, status_code=201)
def add_question(quiz_id: uuid.UUID, body: a.QuestionIn, ctx: Ctx = Depends(staff_ctx)):
    return svc.add_question(ctx, quiz_id, _question_data(body))


@router.post("/quizzes/{quiz_id}/questions/reorder", status_code=204)
def reorder_questions(quiz_id: uuid.UUID, body: s.ReorderIn, ctx: Ctx = Depends(staff_ctx)):
    svc.reorder_questions(ctx, quiz_id, body.ids)
    return Response(status_code=204)


@router.patch("/questions/{question_id}", response_model=a.QuestionAdmin)
def update_question(question_id: uuid.UUID, body: a.QuestionPatch, ctx: Ctx = Depends(staff_ctx)):
    changes = body.model_dump(exclude_unset=True)
    if changes.get("options") is not None:
        changes["options"] = [dict(o) for o in changes["options"]]
    return svc.update_question(ctx, question_id, changes)


@router.delete("/questions/{question_id}", status_code=204)
def delete_question(question_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    svc.delete_question(ctx, question_id)
    return Response(status_code=204)


# ---- exercises ----
@router.get("/lessons/{lesson_id}/exercises", response_model=list[a.ExerciseAdmin])
def exercises(lesson_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.list_exercises(ctx, lesson_id)


@router.post("/lessons/{lesson_id}/exercises", response_model=a.ExerciseAdmin, status_code=201)
def create_exercise(lesson_id: uuid.UUID, body: a.ExerciseIn, ctx: Ctx = Depends(staff_ctx)):
    return svc.create_exercise(ctx, lesson_id, body.model_dump())


@router.get("/exercises/{exercise_id}", response_model=a.ExerciseAdmin)
def get_exercise(exercise_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.get_exercise(ctx, exercise_id)


@router.patch("/exercises/{exercise_id}", response_model=a.ExerciseAdmin)
def update_exercise(exercise_id: uuid.UUID, body: a.ExercisePatch, ctx: Ctx = Depends(staff_ctx)):
    return svc.update_exercise(ctx, exercise_id, body.model_dump(exclude_unset=True))


@router.post("/exercises/{exercise_id}/publish", response_model=s.PublishOut)
def publish_exercise(exercise_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.set_exercise_status(ctx, exercise_id, True)


@router.post("/exercises/{exercise_id}/unpublish", response_model=s.PublishOut)
def unpublish_exercise(exercise_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.set_exercise_status(ctx, exercise_id, False)


@router.delete("/exercises/{exercise_id}", status_code=204)
def delete_exercise(exercise_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    svc.delete_exercise(ctx, exercise_id)
    return Response(status_code=204)


# ---- test cases ----
@router.get("/exercises/{exercise_id}/test-cases", response_model=list[a.TestCaseAdmin])
def test_cases(exercise_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    return svc.list_test_cases(ctx, exercise_id)


@router.post("/exercises/{exercise_id}/test-cases", response_model=a.TestCaseAdmin, status_code=201)
def add_test_case(exercise_id: uuid.UUID, body: a.TestCaseIn, ctx: Ctx = Depends(staff_ctx)):
    return svc.add_test_case(ctx, exercise_id, body.model_dump())


@router.delete("/exercises/{exercise_id}/test-cases/{case_id}", status_code=204)
def delete_test_case(exercise_id: uuid.UUID, case_id: uuid.UUID, ctx: Ctx = Depends(staff_ctx)):
    svc.delete_test_case(ctx, exercise_id, case_id)
    return Response(status_code=204)

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.identity import Profile
from app.models.progress import Bookmark, UserProgress
from app.schemas.learning import (
    BookmarkOut,
    CourseDetailOut,
    CourseOut,
    CoursePage,
    DashboardOut,
    EnrollmentOut,
    LessonOut,
    PathOut,
    PositionIn,
    ProgressOut,
)
from app.services import learning as svc
from app.services import learning_logic as logic

router = APIRouter(tags=["learning"])


# ---- Public catalog ----


@router.get("/learning-paths", response_model=list[PathOut])
def learning_paths(db: Session = Depends(get_db)):
    return svc.list_paths(db)


@router.get("/courses", response_model=CoursePage)
def courses(
    path: str | None = Query(None, max_length=100),
    level: str | None = Query(None, pattern="^(beginner|intermediate|advanced)$"),
    q: str | None = Query(None, max_length=100),
    is_free: bool | None = None,
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
):
    items, total = svc.search_courses(
        db, path_slug=path, level=level, q=q, is_free=is_free, page=page, page_size=page_size
    )
    return CoursePage(items=[CourseOut.model_validate(c) for c in items], page=page, page_size=page_size, total=total)


@router.get("/courses/{slug}", response_model=CourseDetailOut)
def course_detail(slug: str, db: Session = Depends(get_db)):
    course = svc.get_published_course_by_slug(db, slug)
    quizzes = svc.published_quizzes(db, course.id)
    return CourseDetailOut(
        **CourseOut.model_validate(course).model_dump(), modules=svc.published_outline(course), quizzes=quizzes
    )


# ---- Enrollment and progress ----


@router.post("/courses/{course_id}/enroll", response_model=ProgressOut, status_code=201)
def enroll(course_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    svc.enroll(db, user, course_id)
    return svc.course_progress(db, user, course_id)


@router.get("/courses/{course_id}/resume", response_model=ProgressOut)
def resume(course_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.core.errors import AppError

    if svc.get_enrollment(db, user, course_id) is None:
        raise AppError(403, "not_enrolled", "Enroll in this course first")
    return svc.course_progress(db, user, course_id)


@router.get("/me/enrollments", response_model=list[EnrollmentOut])
def my_enrollments(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.my_enrollments(db, user)


@router.get("/me/dashboard", response_model=DashboardOut)
def my_dashboard(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.dashboard(db, user)


# ---- Lessons ----


@router.get("/lessons/{lesson_id}", response_model=LessonOut)
def lesson(lesson_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson_obj, course_id = svc.require_lesson_access(db, user, lesson_id)
    ordered = svc.ordered_published_lesson_ids(db, course_id)
    previous_id, next_id = logic.neighbours(ordered, lesson_id)
    progress = db.scalar(
        select(UserProgress).where(UserProgress.user_id == user.id, UserProgress.lesson_id == lesson_id)
    )
    bookmarked = (
        db.scalar(select(Bookmark.id).where(Bookmark.user_id == user.id, Bookmark.lesson_id == lesson_id)) is not None
    )
    return LessonOut(
        id=lesson_obj.id,
        course_id=course_id,
        title=lesson_obj.title,
        content_md=lesson_obj.content_md,
        estimated_minutes=lesson_obj.estimated_minutes,
        examples=lesson_obj.examples,
        resources=lesson_obj.resources,
        previous_lesson_id=previous_id,
        next_lesson_id=next_id,
        completed=bool(progress and progress.completed_at),
        bookmarked=bookmarked,
        last_position=progress.last_position if progress else None,
    )


@router.post("/lessons/{lesson_id}/complete", response_model=ProgressOut)
def complete_lesson(lesson_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.mark_complete(db, user, lesson_id)


@router.put("/lessons/{lesson_id}/position", status_code=204)
def save_position(
    lesson_id: uuid.UUID, body: PositionIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)
):
    svc.save_position(db, user, lesson_id, body.position)
    return Response(status_code=204)


# ---- Bookmarks ----


@router.get("/me/bookmarks", response_model=list[BookmarkOut])
def bookmarks(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.list_bookmarks(db, user)


@router.put("/lessons/{lesson_id}/bookmark", status_code=204)
def add_bookmark(lesson_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    svc.add_bookmark(db, user, lesson_id)
    return Response(status_code=204)


@router.delete("/lessons/{lesson_id}/bookmark", status_code=204)
def remove_bookmark(lesson_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    svc.remove_bookmark(db, user, lesson_id)
    return Response(status_code=204)

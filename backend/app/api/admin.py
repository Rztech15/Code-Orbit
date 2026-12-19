"""Admin endpoints. Instructors may use the curriculum endpoints for their assigned courses only;
everything else is admin-only. The service layer enforces both rules."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_staff
from app.core.config import settings
from app.core.db import get_db
from app.core.http_security import request_ip
from app.models.identity import Profile
from app.schemas import admin as s
from app.services import admin as svc

router = APIRouter(prefix="/admin", tags=["admin"])


def staff_ctx(request: Request, user: Profile = Depends(require_staff), db: Session = Depends(get_db)) -> svc.Ctx:
    return svc.Ctx(db=db, actor=user, ip=request_ip(request, settings.trusted_proxies))


def admin_ctx(request: Request, user: Profile = Depends(require_admin), db: Session = Depends(get_db)) -> svc.Ctx:
    return svc.Ctx(db=db, actor=user, ip=request_ip(request, settings.trusted_proxies))


def _data(body, exclude_unset: bool = False) -> dict:
    return body.model_dump(exclude_unset=exclude_unset)


# ---- learning paths ----
@router.get("/learning-paths", response_model=list[s.PathAdmin])
def paths(ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.list_paths(ctx)


@router.post("/learning-paths", response_model=s.PathAdmin, status_code=201)
def create_path(body: s.PathIn, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.create_path(ctx, _data(body))


@router.patch("/learning-paths/{path_id}", response_model=s.PathAdmin)
def update_path(path_id: uuid.UUID, body: s.PathPatch, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.update_path(ctx, path_id, _data(body, True))


@router.post("/learning-paths/{path_id}/publish", response_model=s.PathAdmin)
def publish_path(path_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.set_path_status(ctx, path_id, True)


@router.post("/learning-paths/{path_id}/unpublish", response_model=s.PathAdmin)
def unpublish_path(path_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.set_path_status(ctx, path_id, False)


# ---- courses ----
@router.get("/courses", response_model=list[s.CourseAdmin])
def courses(ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.list_courses(ctx)


@router.post("/courses", response_model=s.CourseAdmin, status_code=201)
def create_course(body: s.CourseIn, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.create_course(ctx, _data(body))


@router.get("/courses/{course_id}", response_model=s.CourseTree)
def course_tree(course_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.course_tree(ctx, course_id)


@router.patch("/courses/{course_id}", response_model=s.CourseAdmin)
def update_course(course_id: uuid.UUID, body: s.CoursePatch, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.update_course(ctx, course_id, _data(body, True))


@router.post("/courses/{course_id}/publish", response_model=s.PublishOut)
def publish_course(course_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.set_course_status(ctx, course_id, True)


@router.post("/courses/{course_id}/unpublish", response_model=s.PublishOut)
def unpublish_course(course_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.set_course_status(ctx, course_id, False)


@router.post("/courses/{course_id}/archive", response_model=s.PublishOut)
def archive_course(course_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.set_course_archived(ctx, course_id)


@router.delete("/courses/{course_id}", status_code=204)
def delete_course(course_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    svc.delete_course(ctx, course_id)
    return Response(status_code=204)


@router.get("/courses/{course_id}/versions", response_model=list[s.VersionOut])
def course_versions(course_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.list_versions(ctx, "course", course_id)


@router.post("/courses/{course_id}/instructors", status_code=204)
def add_instructor(course_id: uuid.UUID, body: s.InstructorIn, ctx: svc.Ctx = Depends(admin_ctx)):
    svc.add_instructor(ctx, course_id, body.user_id)
    return Response(status_code=204)


@router.delete("/courses/{course_id}/instructors/{user_id}", status_code=204)
def remove_instructor(course_id: uuid.UUID, user_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    svc.remove_instructor(ctx, course_id, user_id)
    return Response(status_code=204)


# ---- modules ----
@router.post("/courses/{course_id}/modules", response_model=s.ModuleAdmin, status_code=201)
def create_module(course_id: uuid.UUID, body: s.ModuleIn, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.create_module(ctx, course_id, _data(body))


@router.post("/courses/{course_id}/modules/reorder", status_code=204)
def reorder_modules(course_id: uuid.UUID, body: s.ReorderIn, ctx: svc.Ctx = Depends(staff_ctx)):
    svc.reorder(ctx, "module", course_id, body.ids)
    return Response(status_code=204)


@router.patch("/modules/{module_id}", response_model=s.ModuleAdmin)
def update_module(module_id: uuid.UUID, body: s.ModulePatch, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.update_item(ctx, "module", module_id, _data(body, True))


@router.post("/modules/{module_id}/publish", response_model=s.PublishOut)
def publish_module(module_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.set_item_status(ctx, "module", module_id, True)


@router.post("/modules/{module_id}/unpublish", response_model=s.PublishOut)
def unpublish_module(module_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.set_item_status(ctx, "module", module_id, False)


@router.delete("/modules/{module_id}", status_code=204)
def delete_module(module_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    svc.delete_item(ctx, "module", module_id)
    return Response(status_code=204)


# ---- chapters ----
@router.post("/modules/{module_id}/chapters", response_model=s.ChapterAdmin, status_code=201)
def create_chapter(module_id: uuid.UUID, body: s.ChapterIn, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.create_chapter(ctx, module_id, _data(body))


@router.post("/modules/{module_id}/chapters/reorder", status_code=204)
def reorder_chapters(module_id: uuid.UUID, body: s.ReorderIn, ctx: svc.Ctx = Depends(staff_ctx)):
    svc.reorder(ctx, "chapter", module_id, body.ids)
    return Response(status_code=204)


@router.patch("/chapters/{chapter_id}", response_model=s.ChapterAdmin)
def update_chapter(chapter_id: uuid.UUID, body: s.ChapterIn, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.update_item(ctx, "chapter", chapter_id, _data(body, True))


@router.post("/chapters/{chapter_id}/publish", response_model=s.PublishOut)
def publish_chapter(chapter_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.set_item_status(ctx, "chapter", chapter_id, True)


@router.post("/chapters/{chapter_id}/unpublish", response_model=s.PublishOut)
def unpublish_chapter(chapter_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.set_item_status(ctx, "chapter", chapter_id, False)


@router.delete("/chapters/{chapter_id}", status_code=204)
def delete_chapter(chapter_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    svc.delete_item(ctx, "chapter", chapter_id)
    return Response(status_code=204)


# ---- lessons ----
@router.post("/chapters/{chapter_id}/lessons", response_model=s.LessonAdmin, status_code=201)
def create_lesson(chapter_id: uuid.UUID, body: s.LessonIn, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.create_lesson(ctx, chapter_id, _data(body))


@router.post("/chapters/{chapter_id}/lessons/reorder", status_code=204)
def reorder_lessons(chapter_id: uuid.UUID, body: s.ReorderIn, ctx: svc.Ctx = Depends(staff_ctx)):
    svc.reorder(ctx, "lesson", chapter_id, body.ids)
    return Response(status_code=204)


@router.get("/lessons/{lesson_id}", response_model=s.LessonAdmin)
def get_lesson(lesson_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.get_lesson(ctx, lesson_id)


@router.patch("/lessons/{lesson_id}", response_model=s.LessonAdmin)
def update_lesson(lesson_id: uuid.UUID, body: s.LessonPatch, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.update_item(ctx, "lesson", lesson_id, _data(body, True))


@router.post("/lessons/{lesson_id}/publish", response_model=s.PublishOut)
def publish_lesson(lesson_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.set_item_status(ctx, "lesson", lesson_id, True)


@router.post("/lessons/{lesson_id}/unpublish", response_model=s.PublishOut)
def unpublish_lesson(lesson_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.set_item_status(ctx, "lesson", lesson_id, False)


@router.delete("/lessons/{lesson_id}", status_code=204)
def delete_lesson(lesson_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    svc.delete_item(ctx, "lesson", lesson_id)
    return Response(status_code=204)


@router.get("/lessons/{lesson_id}/versions", response_model=list[s.VersionOut])
def lesson_versions(lesson_id: uuid.UUID, ctx: svc.Ctx = Depends(staff_ctx)):
    return svc.list_versions(ctx, "lesson", lesson_id)


@router.post("/lessons/{lesson_id}/restore/{version}", response_model=s.LessonAdmin)
def restore_lesson(lesson_id: uuid.UUID, version: int, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.restore_lesson_version(ctx, lesson_id, version)


# ---- knowledge base ----
@router.get("/knowledge/faq", response_model=list[s.FaqAdmin])
def list_faq(ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_list(ctx, "faq")


@router.post("/knowledge/faq", response_model=s.FaqAdmin, status_code=201)
def create_faq(body: s.FaqIn, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_create(ctx, "faq", _data(body))


@router.patch("/knowledge/faq/{row_id}", response_model=s.FaqAdmin)
def update_faq(row_id: uuid.UUID, body: s.FaqPatch, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_update(ctx, "faq", row_id, _data(body, True))


@router.post("/knowledge/faq/{row_id}/publish", response_model=s.PublishOut)
def publish_faq(row_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_set_status(ctx, "faq", row_id, True)


@router.post("/knowledge/faq/{row_id}/unpublish", response_model=s.PublishOut)
def unpublish_faq(row_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_set_status(ctx, "faq", row_id, False)


@router.delete("/knowledge/faq/{row_id}", status_code=204)
def delete_faq(row_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    svc.kb_delete(ctx, "faq", row_id)
    return Response(status_code=204)


@router.get("/knowledge/articles", response_model=list[s.ArticleAdmin])
def list_articles(ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_list(ctx, "article")


@router.post("/knowledge/articles", response_model=s.ArticleAdmin, status_code=201)
def create_article(body: s.ArticleIn, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_create(ctx, "article", _data(body))


@router.patch("/knowledge/articles/{row_id}", response_model=s.ArticleAdmin)
def update_article(row_id: uuid.UUID, body: s.ArticlePatch, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_update(ctx, "article", row_id, _data(body, True))


@router.post("/knowledge/articles/{row_id}/publish", response_model=s.PublishOut)
def publish_article(row_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_set_status(ctx, "article", row_id, True)


@router.post("/knowledge/articles/{row_id}/unpublish", response_model=s.PublishOut)
def unpublish_article(row_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.kb_set_status(ctx, "article", row_id, False)


@router.delete("/knowledge/articles/{row_id}", status_code=204)
def delete_article(row_id: uuid.UUID, ctx: svc.Ctx = Depends(admin_ctx)):
    svc.kb_delete(ctx, "article", row_id)
    return Response(status_code=204)


# ---- users, audit, reports ----
@router.get("/users", response_model=s.UserPage)
def users(q: str | None = Query(None, max_length=100), page: int = Query(1, ge=1),
          page_size: int = Query(20, ge=1, le=100), ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.list_users(ctx, q, page, page_size)


@router.patch("/users/{user_id}", response_model=s.UserAdmin)
def update_user(user_id: uuid.UUID, body: s.UserPatch, ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.update_user(ctx, user_id, body.roles, body.is_active)


@router.get("/audit-logs", response_model=s.AuditPage)
def audit_logs(entity_type: str | None = Query(None, max_length=60), actor_id: uuid.UUID | None = None,
               page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
               ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.list_audit(ctx, entity_type, actor_id, page, page_size)


@router.get("/reports/overview", response_model=s.Overview)
def overview(ctx: svc.Ctx = Depends(admin_ctx)):
    return svc.overview(ctx)

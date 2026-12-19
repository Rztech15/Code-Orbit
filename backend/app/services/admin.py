"""Admin operations: curriculum, knowledge base, users, audit and reports.

Every write records an audit entry in the same transaction as the change, so a change and its
audit line either both exist or neither does.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import ADMIN_ROLES
from app.core.errors import AppError, bad_request, conflict, not_found
from app.models.assessment import QuizAttempt
from app.models.identity import Profile, UserSession
from app.models.learning import Chapter, Course, CourseInstructor, LearningPath, Lesson, Module
from app.models.platform import (
    AuditLog,
    CodeSubmission,
    ContentVersion,
    KnowledgeArticle,
    KnowledgeFaq,
    Message,
)
from app.models.progress import Enrollment, UserProgress
from app.services import admin_logic as logic
from app.services.auth import get_or_create_role
from app.services.learning_logic import escape_like


@dataclass
class Ctx:
    """Who is acting, and from where."""

    db: Session
    actor: Profile
    ip: str | None = None

    @property
    def is_admin(self) -> bool:
        return bool(set(self.actor.role_keys) & set(ADMIN_ROLES))


def _fields(obj, names: tuple[str, ...]) -> dict:
    return {n: getattr(obj, n) for n in names}


def _audit(ctx: Ctx, action: str, entity_type: str, entity_id, diff: dict | None = None) -> None:
    ctx.db.add(AuditLog(actor_id=ctx.actor.id, action=action, entity_type=entity_type,
                        entity_id=str(entity_id), diff=diff or None, ip=ctx.ip))


def _commit(ctx: Ctx) -> None:
    try:
        ctx.db.commit()
    except IntegrityError:
        ctx.db.rollback()
        raise conflict("That change conflicts with existing data, for example a duplicate address (slug).") from None


def _need(obj):
    if obj is None:
        raise not_found()
    return obj


def _refuse(message: str, status: int = 409, code: str = "conflict"):
    return AppError(status, code, message)


def _check_slug(slug: str) -> None:
    if not logic.is_valid_slug(slug):
        raise AppError(422, "validation_error", "The slug may only use lower-case letters, digits and single hyphens.")


# ---- access scoping ----


def _course_of(db: Session, kind: str, entity) -> uuid.UUID:
    if kind == "course":
        return entity.id
    if kind == "module":
        return entity.course_id
    if kind == "chapter":
        return _need(db.get(Module, entity.module_id)).course_id
    chapter = _need(db.get(Chapter, entity.chapter_id))
    return _need(db.get(Module, chapter.module_id)).course_id


def _can_edit_course(ctx: Ctx, course_id: uuid.UUID) -> None:
    from app.api.deps import ensure_course_access

    ensure_course_access(ctx.db, ctx.actor, course_id)


def _require_admin(ctx: Ctx) -> None:
    if not ctx.is_admin:
        from app.core.errors import forbidden

        raise forbidden()


# ---- versions ----

COURSE_FIELDS = ("slug", "title", "description", "level", "is_free", "learning_path_id")
LESSON_FIELDS = ("slug", "title", "content_md", "estimated_minutes")


def _next_version(db: Session, entity_type: str, entity_id: uuid.UUID) -> int:
    latest = db.scalar(select(func.max(ContentVersion.version)).where(
        ContentVersion.entity_type == entity_type, ContentVersion.entity_id == entity_id))
    return (latest or 0) + 1


def _save_version(ctx: Ctx, entity_type: str, entity_id: uuid.UUID, snapshot: dict) -> int:
    version = _next_version(ctx.db, entity_type, entity_id)
    ctx.db.add(ContentVersion(entity_type=entity_type, entity_id=entity_id, version=version,
                              snapshot=snapshot, created_by=ctx.actor.id))
    return version


def _jsonable(d: dict) -> dict:
    return {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in d.items()}


# ---- learning paths ----


def create_path(ctx: Ctx, data: dict) -> LearningPath:
    _require_admin(ctx)
    _check_slug(data["slug"])
    path = LearningPath(**data)
    ctx.db.add(path)
    ctx.db.flush()
    _audit(ctx, "create", "learning_path", path.id, logic.make_diff(None, data))
    _commit(ctx)
    return path


def list_paths(ctx: Ctx) -> list[LearningPath]:
    return list(ctx.db.scalars(select(LearningPath).order_by(LearningPath.sort_order, LearningPath.title)))


def update_path(ctx: Ctx, path_id: uuid.UUID, changes: dict) -> LearningPath:
    _require_admin(ctx)
    path = _need(ctx.db.get(LearningPath, path_id))
    if "slug" in changes:
        _check_slug(changes["slug"])
    before = _fields(path, tuple(changes))
    for k, v in changes.items():
        setattr(path, k, v)
    _audit(ctx, "update", "learning_path", path.id, logic.make_diff(before, changes))
    _commit(ctx)
    return path


def set_path_status(ctx: Ctx, path_id: uuid.UUID, publish: bool) -> LearningPath:
    _require_admin(ctx)
    path = _need(ctx.db.get(LearningPath, path_id))
    if publish:
        blockers = logic.path_publish_blockers(path.title)
        if blockers:
            raise _refuse(" ".join(blockers), 409, "not_ready")
    old = path.status
    path.status = "published" if publish else "draft"
    _audit(ctx, "publish" if publish else "unpublish", "learning_path", path.id,
           logic.make_diff({"status": old}, {"status": path.status}))
    _commit(ctx)
    return path


# ---- courses ----


def _check_path(db: Session, path_id: uuid.UUID | None) -> None:
    if path_id is not None and db.get(LearningPath, path_id) is None:
        raise bad_request("That learning path does not exist.")


def create_course(ctx: Ctx, data: dict) -> Course:
    _require_admin(ctx)
    _check_slug(data["slug"])
    _check_path(ctx.db, data.get("learning_path_id"))
    course = Course(**data)
    ctx.db.add(course)
    ctx.db.flush()
    _audit(ctx, "create", "course", course.id, logic.make_diff(None, _jsonable(data)))
    _commit(ctx)
    return course


def list_courses(ctx: Ctx) -> list[Course]:
    query = select(Course).order_by(Course.title)
    if not ctx.is_admin:  # instructors only see their own courses
        query = query.join(CourseInstructor, CourseInstructor.course_id == Course.id).where(
            CourseInstructor.user_id == ctx.actor.id)
    return list(ctx.db.scalars(query))


def get_course(ctx: Ctx, course_id: uuid.UUID) -> Course:
    course = _need(ctx.db.get(Course, course_id))
    _can_edit_course(ctx, course.id)
    return course


def course_tree(ctx: Ctx, course_id: uuid.UUID) -> dict:
    course = get_course(ctx, course_id)
    modules = ctx.db.scalars(select(Module).where(Module.course_id == course.id).order_by(Module.sort_order)).all()
    module_ids = [m.id for m in modules]
    chapters = ctx.db.scalars(select(Chapter).where(Chapter.module_id.in_(module_ids)).order_by(Chapter.sort_order)).all() if module_ids else []
    chapter_ids = [c.id for c in chapters]
    lessons = ctx.db.scalars(select(Lesson).where(Lesson.chapter_id.in_(chapter_ids)).order_by(Lesson.sort_order)).all() if chapter_ids else []
    by_chapter: dict = {}
    for lesson in lessons:
        by_chapter.setdefault(lesson.chapter_id, []).append(lesson)
    by_module: dict = {}
    for chapter in chapters:
        chapter_view = {"id": chapter.id, "title": chapter.title, "status": chapter.status,
                        "lessons": [{"id": l.id, "title": l.title, "status": l.status} for l in by_chapter.get(chapter.id, [])]}
        by_module.setdefault(chapter.module_id, []).append(chapter_view)
    return {"course": course, "modules": [
        {"id": m.id, "title": m.title, "status": m.status, "chapters": by_module.get(m.id, [])} for m in modules]}


def update_course(ctx: Ctx, course_id: uuid.UUID, changes: dict) -> Course:
    course = get_course(ctx, course_id)
    if not ctx.is_admin and ({"is_free", "learning_path_id", "slug"} & set(changes)):
        from app.core.errors import forbidden

        raise forbidden("Only an admin can change the address, price tier or learning path of a course.")
    if "slug" in changes:
        _check_slug(changes["slug"])
    if "learning_path_id" in changes:
        _check_path(ctx.db, changes["learning_path_id"])
    before = _fields(course, tuple(changes))
    for k, v in changes.items():
        setattr(course, k, v)
    _audit(ctx, "update", "course", course.id, logic.make_diff(_jsonable(before), _jsonable(changes)))
    _commit(ctx)
    return course


def _published_lesson_count(db: Session, course_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count(Lesson.id))
        .join(Chapter, Chapter.id == Lesson.chapter_id)
        .join(Module, Module.id == Chapter.module_id)
        .where(Module.course_id == course_id, Lesson.status == "published",
               Chapter.status == "published", Module.status == "published")
    ) or 0


def _course_snapshot(ctx: Ctx, course: Course) -> dict:
    tree = course_tree(ctx, course.id)
    return {
        "fields": _jsonable(_fields(course, COURSE_FIELDS)),
        "modules": [
            {"id": str(m["id"]), "title": m["title"], "chapters": [
                {"id": str(c["id"]), "title": c["title"],
                 "lessons": [{"id": str(l["id"]), "title": l["title"]} for l in c["lessons"]]}
                for c in m["chapters"]]} for m in tree["modules"]],
    }


def set_course_status(ctx: Ctx, course_id: uuid.UUID, publish: bool) -> dict:
    course = get_course(ctx, course_id)
    version = None
    if publish:
        blockers = logic.course_publish_blockers(
            course.title, course.description, _published_lesson_count(ctx.db, course.id))
        if blockers:
            raise _refuse(" ".join(blockers), 409, "not_ready")
        course.current_version = version = _save_version(ctx, "course", course.id, _course_snapshot(ctx, course))
    old = course.status
    course.status = "published" if publish else "draft"
    _audit(ctx, "publish" if publish else "unpublish", "course", course.id,
           logic.make_diff({"status": old}, {"status": course.status}))
    _commit(ctx)
    return {"id": course.id, "status": course.status, "version": version}


def delete_course(ctx: Ctx, course_id: uuid.UUID) -> None:
    _require_admin(ctx)
    course = _need(ctx.db.get(Course, course_id))
    if course.status == "published":
        raise _refuse("Unpublish the course before deleting it.")
    enrolled = ctx.db.scalar(select(func.count(Enrollment.id)).where(Enrollment.course_id == course.id))
    if enrolled:
        raise _refuse("Students are enrolled in this course. Archive it instead of deleting it.")
    ctx.db.delete(course)
    _audit(ctx, "delete", "course", course_id, {"title": [course.title, None]})
    _commit(ctx)


def set_course_archived(ctx: Ctx, course_id: uuid.UUID) -> dict:
    _require_admin(ctx)
    course = _need(ctx.db.get(Course, course_id))
    old, course.status = course.status, "archived"
    _audit(ctx, "archive", "course", course.id, logic.make_diff({"status": old}, {"status": "archived"}))
    _commit(ctx)
    return {"id": course.id, "status": course.status, "version": None}


def add_instructor(ctx: Ctx, course_id: uuid.UUID, user_id: uuid.UUID) -> None:
    _require_admin(ctx)
    course = _need(ctx.db.get(Course, course_id))
    user = _need(ctx.db.get(Profile, user_id))
    if "instructor" not in user.role_keys:
        raise bad_request("That user does not have the instructor role.")
    exists = ctx.db.scalar(select(CourseInstructor).where(
        CourseInstructor.course_id == course.id, CourseInstructor.user_id == user.id))
    if exists is None:
        ctx.db.add(CourseInstructor(course_id=course.id, user_id=user.id))
        _audit(ctx, "assign_instructor", "course", course.id, {"user_id": [None, str(user.id)]})
        _commit(ctx)


def remove_instructor(ctx: Ctx, course_id: uuid.UUID, user_id: uuid.UUID) -> None:
    _require_admin(ctx)
    result = ctx.db.execute(delete(CourseInstructor).where(
        CourseInstructor.course_id == course_id, CourseInstructor.user_id == user_id))
    if result.rowcount:
        _audit(ctx, "unassign_instructor", "course", course_id, {"user_id": [str(user_id), None]})
        _commit(ctx)


# ---- modules, chapters, lessons ----


def _next_order(db: Session, model, parent_col, parent_id) -> int:
    return (db.scalar(select(func.max(model.sort_order)).where(parent_col == parent_id)) or 0) + 1


def create_module(ctx: Ctx, course_id: uuid.UUID, data: dict) -> Module:
    _can_edit_course(ctx, _need(ctx.db.get(Course, course_id)).id)
    module = Module(course_id=course_id, sort_order=_next_order(ctx.db, Module, Module.course_id, course_id), **data)
    ctx.db.add(module)
    ctx.db.flush()
    _audit(ctx, "create", "module", module.id, logic.make_diff(None, data))
    _commit(ctx)
    return module


def create_chapter(ctx: Ctx, module_id: uuid.UUID, data: dict) -> Chapter:
    module = _need(ctx.db.get(Module, module_id))
    _can_edit_course(ctx, module.course_id)
    chapter = Chapter(module_id=module.id, sort_order=_next_order(ctx.db, Chapter, Chapter.module_id, module.id), **data)
    ctx.db.add(chapter)
    ctx.db.flush()
    _audit(ctx, "create", "chapter", chapter.id, logic.make_diff(None, data))
    _commit(ctx)
    return chapter


def create_lesson(ctx: Ctx, chapter_id: uuid.UUID, data: dict) -> Lesson:
    chapter = _need(ctx.db.get(Chapter, chapter_id))
    _can_edit_course(ctx, _course_of(ctx.db, "chapter", chapter))
    data = dict(data)
    data["slug"] = data.get("slug") or logic.slugify(data["title"])
    _check_slug(data["slug"])
    lesson = Lesson(chapter_id=chapter.id, sort_order=_next_order(ctx.db, Lesson, Lesson.chapter_id, chapter.id), **data)
    ctx.db.add(lesson)
    ctx.db.flush()
    _audit(ctx, "create", "lesson", lesson.id, logic.make_diff(None, data))
    _commit(ctx)
    return lesson


_KINDS = {"module": Module, "chapter": Chapter, "lesson": Lesson}


def _load(ctx: Ctx, kind: str, entity_id: uuid.UUID):
    entity = _need(ctx.db.get(_KINDS[kind], entity_id))
    _can_edit_course(ctx, _course_of(ctx.db, kind, entity))
    return entity


def get_lesson(ctx: Ctx, lesson_id: uuid.UUID) -> Lesson:
    return _load(ctx, "lesson", lesson_id)


def update_item(ctx: Ctx, kind: str, entity_id: uuid.UUID, changes: dict):
    entity = _load(ctx, kind, entity_id)
    if "slug" in changes:
        _check_slug(changes["slug"])
    before = _fields(entity, tuple(changes))
    for k, v in changes.items():
        setattr(entity, k, v)
    _audit(ctx, "update", kind, entity.id, logic.make_diff(before, changes))
    _commit(ctx)
    return entity


def set_item_status(ctx: Ctx, kind: str, entity_id: uuid.UUID, publish: bool) -> dict:
    entity = _load(ctx, kind, entity_id)
    version = None
    if publish and kind == "lesson":
        blockers = logic.lesson_publish_blockers(entity.title, entity.content_md)
        if blockers:
            raise _refuse(" ".join(blockers), 409, "not_ready")
        version = _save_version(ctx, "lesson", entity.id, _jsonable(_fields(entity, LESSON_FIELDS)))
    old = entity.status
    entity.status = "published" if publish else "draft"
    _audit(ctx, "publish" if publish else "unpublish", kind, entity.id,
           logic.make_diff({"status": old}, {"status": entity.status}))
    _commit(ctx)
    return {"id": entity.id, "status": entity.status, "version": version}


def delete_item(ctx: Ctx, kind: str, entity_id: uuid.UUID) -> None:
    entity = _load(ctx, kind, entity_id)
    if entity.status == "published":
        raise _refuse("Unpublish this before deleting it.")
    if kind == "lesson":
        done = ctx.db.scalar(select(func.count(UserProgress.id)).where(UserProgress.lesson_id == entity.id))
        if done:
            raise _refuse("Students have progress on this lesson. Keep it as a draft instead of deleting it.")
    title = entity.title
    ctx.db.delete(entity)
    _audit(ctx, "delete", kind, entity_id, {"title": [title, None]})
    _commit(ctx)


def reorder(ctx: Ctx, kind: str, parent_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    """Sets the order of every item under one parent. The database constraint is deferrable,
    so the swap happens inside a single transaction."""
    model, parent_col, parent_model = {
        "module": (Module, Module.course_id, Course),
        "chapter": (Chapter, Chapter.module_id, Module),
        "lesson": (Lesson, Lesson.chapter_id, Chapter),
    }[kind]
    parent = _need(ctx.db.get(parent_model, parent_id))
    parent_kind = {"module": "course", "chapter": "module", "lesson": "chapter"}[kind]
    _can_edit_course(ctx, _course_of(ctx.db, parent_kind, parent))
    items = ctx.db.scalars(select(model).where(parent_col == parent_id)).all()
    problem = logic.validate_reorder(ids, [i.id for i in items])
    if problem:
        raise bad_request(problem)
    position = {item_id: n for n, item_id in enumerate(ids, start=1)}
    for item in items:
        item.sort_order = position[item.id]
    _audit(ctx, "reorder", kind, parent_id, {"order": [None, [str(i) for i in ids]]})
    _commit(ctx)


def list_versions(ctx: Ctx, kind: str, entity_id: uuid.UUID) -> list[ContentVersion]:
    if kind == "course":
        get_course(ctx, entity_id)
    else:
        _load(ctx, "lesson", entity_id)
    return list(ctx.db.scalars(select(ContentVersion).where(
        ContentVersion.entity_type == kind, ContentVersion.entity_id == entity_id
    ).order_by(ContentVersion.version.desc())))


def restore_lesson_version(ctx: Ctx, lesson_id: uuid.UUID, version: int) -> Lesson:
    """Copies an older published snapshot back into the lesson as a draft edit. The lesson stays in its
    current status, and the student-visible text only changes if the lesson is already published."""
    _require_admin(ctx)
    lesson = _load(ctx, "lesson", lesson_id)
    row = _need(ctx.db.scalar(select(ContentVersion).where(
        ContentVersion.entity_type == "lesson", ContentVersion.entity_id == lesson_id,
        ContentVersion.version == version)))
    snap = {k: row.snapshot[k] for k in ("title", "content_md", "estimated_minutes") if k in row.snapshot}
    before = _fields(lesson, tuple(snap))
    for k, v in snap.items():
        setattr(lesson, k, v)
    _audit(ctx, "restore", "lesson", lesson.id, {**logic.make_diff(before, snap), "from_version": [None, version]})
    _commit(ctx)
    return lesson


# ---- knowledge base ----

_KB = {"faq": KnowledgeFaq, "article": KnowledgeArticle}


def kb_create(ctx: Ctx, kind: str, data: dict):
    _require_admin(ctx)
    if kind == "article" and data.get("lesson_id") and ctx.db.get(Lesson, data["lesson_id"]) is None:
        raise bad_request("That lesson does not exist.")
    row = _KB[kind](**data)
    ctx.db.add(row)
    ctx.db.flush()
    _audit(ctx, "create", f"knowledge_{kind}", row.id, logic.make_diff(None, _jsonable(data)))
    _commit(ctx)
    return row


def kb_list(ctx: Ctx, kind: str):
    _require_admin(ctx)
    model = _KB[kind]
    return list(ctx.db.scalars(select(model).order_by(model.created_at.desc())))


def kb_update(ctx: Ctx, kind: str, row_id: uuid.UUID, changes: dict):
    _require_admin(ctx)
    row = _need(ctx.db.get(_KB[kind], row_id))
    before = _fields(row, tuple(changes))
    for k, v in changes.items():
        setattr(row, k, v)
    _audit(ctx, "update", f"knowledge_{kind}", row.id, logic.make_diff(_jsonable(before), _jsonable(changes)))
    _commit(ctx)
    return row


def kb_set_status(ctx: Ctx, kind: str, row_id: uuid.UUID, publish: bool) -> dict:
    _require_admin(ctx)
    row = _need(ctx.db.get(_KB[kind], row_id))
    if publish:
        blockers = (logic.faq_publish_blockers(row.question, row.answer) if kind == "faq"
                    else logic.article_publish_blockers(row.title, row.body_md))
        if blockers:
            raise _refuse(" ".join(blockers), 409, "not_ready")
    old, row.status = row.status, "published" if publish else "draft"
    _audit(ctx, "publish" if publish else "unpublish", f"knowledge_{kind}", row.id,
           logic.make_diff({"status": old}, {"status": row.status}))
    _commit(ctx)
    return {"id": row.id, "status": row.status, "version": None}


def kb_delete(ctx: Ctx, kind: str, row_id: uuid.UUID) -> None:
    _require_admin(ctx)
    row = _need(ctx.db.get(_KB[kind], row_id))
    ctx.db.delete(row)
    _audit(ctx, "delete", f"knowledge_{kind}", row_id)
    _commit(ctx)


# ---- users ----


def _user_view(user: Profile) -> dict:
    return {"id": user.id, "email": user.email, "display_name": user.display_name, "is_active": user.is_active,
            "email_verified": user.email_verified_at is not None, "roles": user.role_keys,
            "created_at": user.created_at, "last_login_at": user.last_login_at}


def list_users(ctx: Ctx, q: str | None, page: int, page_size: int) -> dict:
    _require_admin(ctx)
    query = select(Profile)
    if q:
        like = f"%{escape_like(q.strip().lower())}%"
        query = query.where(func.lower(Profile.email).like(like, escape="\\")
                            | func.lower(Profile.display_name).like(like, escape="\\"))
    total = ctx.db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = ctx.db.scalars(query.order_by(Profile.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return {"items": [_user_view(u) for u in rows], "page": page, "page_size": page_size, "total": total}


def update_user(ctx: Ctx, user_id: uuid.UUID, roles: list[str] | None, is_active: bool | None) -> dict:
    _require_admin(ctx)
    user = _need(ctx.db.get(Profile, user_id))
    diff: dict = {}
    if roles is not None:
        new_roles = sorted(set(roles))
        problem = logic.validate_role_change(actor_id=ctx.actor.id, actor_roles=ctx.actor.role_keys,
                                             target_id=user.id, target_roles=user.role_keys, new_roles=new_roles)
        if problem:
            raise AppError(403, "forbidden", problem)
        if "super_admin" in user.role_keys and "super_admin" not in new_roles:
            others = ctx.db.scalar(select(func.count(Profile.id)).where(
                Profile.is_active.is_(True), Profile.id != user.id, Profile.roles.any(key="super_admin")))
            if not others:
                raise _refuse("At least one active super admin must remain.")
        diff.update(logic.make_diff({"roles": user.role_keys}, {"roles": new_roles}))
        user.roles = [get_or_create_role(ctx.db, key) for key in new_roles]
    if is_active is not None and is_active != user.is_active:
        problem = logic.validate_status_change(actor_id=ctx.actor.id, actor_roles=ctx.actor.role_keys,
                                               target_id=user.id, target_roles=user.role_keys, is_active=is_active)
        if problem:
            raise AppError(403, "forbidden", problem)
        diff["is_active"] = [user.is_active, is_active]
        user.is_active = is_active
        if not is_active:  # signs the person out everywhere
            ctx.db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    if diff:
        _audit(ctx, "update", "user", user.id, diff)
        _commit(ctx)
    return _user_view(user)


# ---- audit and reports ----


def list_audit(ctx: Ctx, entity_type: str | None, actor_id: uuid.UUID | None, page: int, page_size: int) -> dict:
    _require_admin(ctx)
    query = select(AuditLog).order_by(AuditLog.created_at.desc())
    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    if actor_id:
        query = query.where(AuditLog.actor_id == actor_id)
    rows = ctx.db.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": rows, "page": page, "page_size": page_size}


def overview(ctx: Ctx) -> dict:
    _require_admin(ctx)
    db = ctx.db

    def count(stmt) -> int:
        return db.scalar(stmt) or 0

    return {
        "users": count(select(func.count(Profile.id))),
        "active_users": count(select(func.count(Profile.id)).where(Profile.is_active.is_(True))),
        "enrollments": count(select(func.count(Enrollment.id))),
        "published_courses": count(select(func.count(Course.id)).where(Course.status == "published")),
        "published_lessons": count(select(func.count(Lesson.id)).where(Lesson.status == "published")),
        "lesson_completions": count(select(func.count(UserProgress.id)).where(UserProgress.completed_at.is_not(None))),
        "quiz_attempts": count(select(func.count(QuizAttempt.id)).where(QuizAttempt.submitted_at.is_not(None))),
        "code_submissions": count(select(func.count(CodeSubmission.id))),
        "unanswered_questions": count(select(func.count(Message.id)).where(
            Message.role == "user", Message.was_answered.is_(False))),
    }

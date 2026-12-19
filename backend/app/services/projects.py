"""Projects, project reviews and certificates."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict, not_found
from app.models.assessment import Quiz, QuizAttempt
from app.models.identity import Profile
from app.models.learning import Course
from app.models.platform import Certificate, Project, ProjectSubmission
from app.services import admin_logic
from app.services import learning as learning_svc
from app.services import project_logic as logic
from app.services.admin import Ctx, _audit, _commit, _need, _refuse, _require_admin


def _now() -> datetime:
    return datetime.now(UTC)


def _invalid(message: str) -> AppError:
    return AppError(422, "validation_error", message)


def _criteria(project: Project) -> list[str]:
    return list((project.evaluation_criteria or {}).get("items", []))


def project_view(project: Project) -> dict:
    return {"id": project.id, "slug": project.slug, "title": project.title, "category": project.category,
            "difficulty": project.difficulty, "requirements_md": project.requirements_md,
            "criteria": _criteria(project), "status": project.status}


# ---- students: projects ----


def list_projects(db: Session, category: str | None) -> list[Project]:
    query = select(Project).where(Project.status == "published").order_by(Project.difficulty, Project.title)
    if category:
        query = query.where(Project.category == category)
    return list(db.scalars(query))


def _published_by_slug(db: Session, slug: str) -> Project:
    project = db.scalar(select(Project).where(Project.slug == slug, Project.status == "published"))
    if project is None:
        raise not_found("Project not found")
    return project


def _my_submissions(db: Session, user: Profile, project_id: uuid.UUID) -> list[ProjectSubmission]:
    return list(db.scalars(select(ProjectSubmission).where(
        ProjectSubmission.project_id == project_id, ProjectSubmission.user_id == user.id
    ).order_by(ProjectSubmission.created_at)))


def project_detail(db: Session, user: Profile, slug: str) -> dict:
    project = _published_by_slug(db, slug)
    mine = _my_submissions(db, user, project.id)
    reason = logic.can_submit([s.status for s in mine])
    return {**project_view(project), "my_submissions": mine, "can_submit": reason is None, "cannot_submit_reason": reason}


def submit_project(db: Session, user: Profile, project_id: uuid.UUID, url: str) -> ProjectSubmission:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.status == "published"))
    if project is None:
        raise not_found("Project not found")
    problem = logic.validate_submission_url(url)
    if problem:
        raise _invalid(problem)
    # Serialize this student's submissions so two tabs cannot both pass the "one open submission" rule.
    db.execute(select(Profile.id).where(Profile.id == user.id).with_for_update())
    reason = logic.can_submit([s.status for s in _my_submissions(db, user, project.id)])
    if reason:
        raise AppError(409, "cannot_submit", reason)
    submission = ProjectSubmission(project_id=project.id, user_id=user.id, repo_or_file_url=url.strip(),
                                   status=logic.SUBMITTED)
    db.add(submission)
    db.commit()
    return submission


def my_project_submissions(db: Session, user: Profile) -> list[dict]:
    rows = db.execute(
        select(ProjectSubmission, Project.title).join(Project, Project.id == ProjectSubmission.project_id)
        .where(ProjectSubmission.user_id == user.id).order_by(ProjectSubmission.created_at.desc())
    ).all()
    return [{**_submission_dict(s), "project_title": title} for s, title in rows]


def _submission_dict(s: ProjectSubmission) -> dict:
    return {"id": s.id, "project_id": s.project_id, "repo_or_file_url": s.repo_or_file_url, "status": s.status,
            "feedback": s.feedback, "created_at": s.created_at, "reviewed_at": s.reviewed_at}


# ---- admin: projects ----


def _check_project_fields(data: dict) -> None:
    if "slug" in data and not admin_logic.is_valid_slug(data["slug"]):
        raise _invalid("The slug may only use lower-case letters, digits and single hyphens.")
    if "criteria" in data and (p := logic.validate_criteria(data["criteria"])):
        raise _invalid(p)


def _store(data: dict) -> dict:
    data = dict(data)
    if "criteria" in data:
        data["evaluation_criteria"] = {"items": data.pop("criteria")}
    return data


def create_project(ctx: Ctx, data: dict) -> Project:
    _require_admin(ctx)
    _check_project_fields(data)
    project = Project(**_store(data))
    ctx.db.add(project)
    ctx.db.flush()
    _audit(ctx, "create", "project", project.id, {"title": [None, project.title]})
    _commit(ctx)
    return project


def list_projects_admin(ctx: Ctx) -> list[Project]:
    _require_admin(ctx)
    return list(ctx.db.scalars(select(Project).order_by(Project.created_at.desc())))


def update_project(ctx: Ctx, project_id: uuid.UUID, changes: dict) -> Project:
    _require_admin(ctx)
    project = _need(ctx.db.get(Project, project_id))
    _check_project_fields(changes)
    stored = _store(changes)
    before = {k: getattr(project, k) for k in stored}
    for k, v in stored.items():
        setattr(project, k, v)
    _audit(ctx, "update", "project", project.id, admin_logic.make_diff(before, stored))
    _commit(ctx)
    return project


def set_project_status(ctx: Ctx, project_id: uuid.UUID, publish: bool) -> dict:
    _require_admin(ctx)
    project = _need(ctx.db.get(Project, project_id))
    if publish:
        blockers = logic.project_publish_blockers(admin_logic.is_valid_slug(project.slug), project.title,
                                                  project.requirements_md, project.category, project.difficulty)
        if blockers:
            raise _refuse(" ".join(blockers), 409, "not_ready")
    old, project.status = project.status, "published" if publish else "draft"
    _audit(ctx, "publish" if publish else "unpublish", "project", project.id,
           admin_logic.make_diff({"status": old}, {"status": project.status}))
    _commit(ctx)
    return {"id": project.id, "status": project.status, "version": None}


def delete_project(ctx: Ctx, project_id: uuid.UUID) -> None:
    _require_admin(ctx)
    project = _need(ctx.db.get(Project, project_id))
    if project.status == "published":
        raise _refuse("Unpublish the project before deleting it.")
    if ctx.db.scalar(select(func.count(ProjectSubmission.id)).where(ProjectSubmission.project_id == project.id)):
        raise _refuse("Students have submitted this project. Keep it as a draft instead of deleting it.")
    ctx.db.delete(project)
    _audit(ctx, "delete", "project", project_id, {"title": [project.title, None]})
    _commit(ctx)


# ---- admin: reviews ----


def list_submissions(ctx: Ctx, status: str | None) -> list[dict]:
    _require_admin(ctx)
    query = (select(ProjectSubmission, Project.title, Profile.display_name)
             .join(Project, Project.id == ProjectSubmission.project_id)
             .join(Profile, Profile.id == ProjectSubmission.user_id)
             .order_by(ProjectSubmission.created_at))  # oldest first: the longest waiting is reviewed first
    if status:
        query = query.where(ProjectSubmission.status == status)
    return [{**_submission_dict(s), "project_title": t, "student_name": n} for s, t, n in ctx.db.execute(query.limit(200))]


def review_submission(ctx: Ctx, submission_id: uuid.UUID, outcome: str, feedback: str | None) -> dict:
    _require_admin(ctx)
    # Lock the row so two reviewers cannot both decide the same submission.
    submission = _need(ctx.db.scalar(select(ProjectSubmission).where(ProjectSubmission.id == submission_id).with_for_update()))
    problem = logic.validate_review(submission.status, outcome, feedback, submission.user_id == ctx.actor.id)
    if problem:
        raise AppError(409 if "already" in problem else 422, "cannot_review", problem)
    old = submission.status
    submission.status, submission.feedback = outcome, (feedback or "").strip() or None
    submission.reviewed_by, submission.reviewed_at = ctx.actor.id, _now()
    _audit(ctx, "review", "project_submission", submission.id, admin_logic.make_diff({"status": old}, {"status": outcome}))
    _commit(ctx)
    title = ctx.db.get(Project, submission.project_id).title
    name = ctx.db.get(Profile, submission.user_id).display_name
    return {**_submission_dict(submission), "project_title": title, "student_name": name}


# ---- certificates ----


def _course_facts(db: Session, user: Profile, course: Course) -> dict:
    progress = learning_svc.course_progress(db, user, course.id)
    quiz_ids = list(db.scalars(select(Quiz.id).where(Quiz.course_id == course.id, Quiz.status == "published")))
    passed = 0
    if quiz_ids:
        passed = db.scalar(select(func.count(func.distinct(QuizAttempt.quiz_id))).where(
            QuizAttempt.user_id == user.id, QuizAttempt.quiz_id.in_(quiz_ids), QuizAttempt.passed.is_(True))) or 0
    return {"total_lessons": progress["total_lessons"], "completed_lessons": progress["completed_lessons"],
            "quizzes_total": len(quiz_ids), "quizzes_passed": passed}


def _existing(db: Session, user: Profile, course_id: uuid.UUID) -> Certificate | None:
    return db.scalar(select(Certificate).where(Certificate.user_id == user.id, Certificate.course_id == course_id))


def _published_course(db: Session, course_id: uuid.UUID) -> Course:
    course = db.scalar(select(Course).where(Course.id == course_id, Course.status == "published"))
    if course is None:
        raise not_found("Course not found")
    return course


def eligibility(db: Session, user: Profile, course_id: uuid.UUID) -> dict:
    course = _published_course(db, course_id)
    facts = _course_facts(db, user, course)
    reasons = logic.certificate_blockers(
        course_published=course.status == "published",
        enrolled=learning_svc.get_enrollment(db, user, course.id) is not None, **facts)
    cert = _existing(db, user, course.id)
    return {"eligible": not reasons, "reasons": reasons, **facts,
            "certificate_code": cert.certificate_code if cert and cert.revoked_at is None else None}


def claim_certificate(db: Session, user: Profile, course_id: uuid.UUID) -> tuple[Certificate, bool]:
    """Issues the certificate once. Asking again returns the same one."""
    course = _published_course(db, course_id)
    cert = _existing(db, user, course.id)
    if cert is not None:
        if cert.revoked_at is not None:
            raise AppError(409, "certificate_revoked", "This certificate was revoked. Contact support.")
        return cert, False
    state = eligibility(db, user, course.id)
    if not state["eligible"]:
        raise AppError(409, "not_eligible", " ".join(state["reasons"]))
    cert = Certificate(user_id=user.id, course_id=course.id, certificate_code=logic.new_certificate_code(), issued_at=_now())
    db.add(cert)
    try:
        db.commit()
    except IntegrityError:  # a second request won the race, or the code collided: use what exists
        db.rollback()
        existing = _existing(db, user, course.id)
        if existing is None:
            raise conflict("Could not issue the certificate. Try again.") from None
        return existing, False
    return cert, True


def _cert_view(cert: Certificate, course: Course, holder: str) -> dict:
    return {"id": cert.id, "code": cert.certificate_code, "course_title": course.title, "course_slug": course.slug,
            "holder_name": holder, "issued_at": cert.issued_at, "revoked": cert.revoked_at is not None}


def cert_dict(db: Session, cert: Certificate) -> dict:
    return _cert_view(cert, db.get(Course, cert.course_id), db.get(Profile, cert.user_id).display_name)


def my_certificates(db: Session, user: Profile) -> list[dict]:
    rows = db.execute(select(Certificate, Course).join(Course, Course.id == Certificate.course_id)
                      .where(Certificate.user_id == user.id).order_by(Certificate.issued_at.desc())).all()
    return [_cert_view(c, course, user.display_name) for c, course in rows]


def verify_certificate(db: Session, raw_code: str) -> dict:
    """Public. Unknown, malformed and revoked codes are told apart only as far as is useful:
    a revoked certificate says so, everything else is a plain 404."""
    code = logic.normalize_certificate_code(raw_code)
    row = None
    if code:
        row = db.execute(select(Certificate, Course.title, Profile.display_name)
                         .join(Course, Course.id == Certificate.course_id)
                         .join(Profile, Profile.id == Certificate.user_id)
                         .where(Certificate.certificate_code == code)).first()
    if row is None:
        raise not_found("No certificate matches that code")
    cert, title, name = row
    return {"valid": cert.revoked_at is None, "holder_name": name, "course_title": title,
            "issued_at": cert.issued_at, "revoked_at": cert.revoked_at}


def list_certificates_admin(ctx: Ctx) -> list[dict]:
    _require_admin(ctx)
    rows = ctx.db.execute(select(Certificate, Course, Profile.display_name)
                          .join(Course, Course.id == Certificate.course_id)
                          .join(Profile, Profile.id == Certificate.user_id)
                          .order_by(Certificate.issued_at.desc()).limit(200)).all()
    return [{**_cert_view(c, course, name), "revoked_at": c.revoked_at, "user_id": c.user_id} for c, course, name in rows]


def revoke_certificate(ctx: Ctx, cert_id: uuid.UUID, reason: str | None) -> dict:
    _require_admin(ctx)
    cert = _need(ctx.db.get(Certificate, cert_id))
    if cert.revoked_at is not None:
        raise _refuse("This certificate is already revoked.")
    cert.revoked_at = _now()
    _audit(ctx, "revoke", "certificate", cert.id, {"revoked": [False, True], **({"reason": [None, reason]} if reason else {})})
    _commit(ctx)
    course = ctx.db.get(Course, cert.course_id)
    holder = ctx.db.get(Profile, cert.user_id).display_name
    return {**_cert_view(cert, course, holder), "revoked_at": cert.revoked_at, "user_id": cert.user_id}

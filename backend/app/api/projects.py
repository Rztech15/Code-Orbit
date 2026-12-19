import uuid

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.admin import admin_ctx
from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.http_security import request_ip
from app.models.identity import Profile
from app.schemas import admin as admin_schemas
from app.schemas import projects as s_
from app.services import projects as svc
from app.services.admin import Ctx
from app.services.ratelimit import enforce

router = APIRouter(tags=["projects"])


# ---- students ----
@router.get("/projects", response_model=list[s_.ProjectOut])
def projects(category: s_.Category | None = None, _: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.list_projects(db, category)


@router.get("/projects/{slug}", response_model=s_.ProjectDetail)
def project(slug: str, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.project_detail(db, user, slug)


@router.post("/projects/{project_id}/submissions", response_model=s_.SubmissionOut, status_code=201)
def submit(project_id: uuid.UUID, body: s_.SubmitIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    enforce("project_submit_user", str(user.id))
    return svc.submit_project(db, user, project_id, body.url)


@router.get("/me/project-submissions", response_model=list[s_.MySubmissionOut])
def my_submissions(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.my_project_submissions(db, user)


# ---- certificates ----
@router.get("/courses/{course_id}/certificate/eligibility", response_model=s_.EligibilityOut)
def eligibility(course_id: uuid.UUID, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.eligibility(db, user, course_id)


@router.post("/courses/{course_id}/certificate", response_model=s_.CertificateOut)
def claim(course_id: uuid.UUID, response: Response, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    cert, created = svc.claim_certificate(db, user, course_id)
    response.status_code = 201 if created else 200
    return svc.cert_dict(db, cert)


@router.get("/me/certificates", response_model=list[s_.CertificateOut])
def my_certificates(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.my_certificates(db, user)


@router.get("/certificates/verify/{code}", response_model=s_.VerifyOut)
def verify(request: Request, code: str = Path(max_length=64), db: Session = Depends(get_db)):
    """Public: no login. Returns the holder's display name and course only."""
    enforce("certificate_verify_ip", request_ip(request, settings.trusted_proxies))
    return svc.verify_certificate(db, code)


# ---- admin ----
admin = APIRouter(prefix="/admin", tags=["admin"])


@admin.get("/projects", response_model=list[s_.ProjectAdmin])
def admin_projects(ctx: Ctx = Depends(admin_ctx)):
    return [svc.project_view(p) for p in svc.list_projects_admin(ctx)]


@admin.post("/projects", response_model=s_.ProjectAdmin, status_code=201)
def create_project(body: s_.ProjectIn, ctx: Ctx = Depends(admin_ctx)):
    return svc.project_view(svc.create_project(ctx, body.model_dump()))


@admin.patch("/projects/{project_id}", response_model=s_.ProjectAdmin)
def update_project(project_id: uuid.UUID, body: s_.ProjectPatch, ctx: Ctx = Depends(admin_ctx)):
    return svc.project_view(svc.update_project(ctx, project_id, body.model_dump(exclude_unset=True)))


@admin.post("/projects/{project_id}/publish", response_model=admin_schemas.PublishOut)
def publish_project(project_id: uuid.UUID, ctx: Ctx = Depends(admin_ctx)):
    return svc.set_project_status(ctx, project_id, True)


@admin.post("/projects/{project_id}/unpublish", response_model=admin_schemas.PublishOut)
def unpublish_project(project_id: uuid.UUID, ctx: Ctx = Depends(admin_ctx)):
    return svc.set_project_status(ctx, project_id, False)


@admin.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: uuid.UUID, ctx: Ctx = Depends(admin_ctx)):
    svc.delete_project(ctx, project_id)
    return Response(status_code=204)


@admin.get("/project-submissions", response_model=list[s_.AdminSubmissionOut])
def submissions(status: str | None = Query(None, max_length=30), ctx: Ctx = Depends(admin_ctx)):
    return svc.list_submissions(ctx, status)


@admin.post("/project-submissions/{submission_id}/review", response_model=s_.AdminSubmissionOut)
def review(submission_id: uuid.UUID, body: s_.ReviewIn, ctx: Ctx = Depends(admin_ctx)):
    return svc.review_submission(ctx, submission_id, body.outcome, body.feedback)


@admin.get("/certificates", response_model=list[s_.AdminCertificateOut])
def admin_certificates(ctx: Ctx = Depends(admin_ctx)):
    return svc.list_certificates_admin(ctx)


@admin.post("/certificates/{cert_id}/revoke", response_model=s_.AdminCertificateOut)
def revoke(cert_id: uuid.UUID, body: s_.RevokeIn, ctx: Ctx = Depends(admin_ctx)):
    return svc.revoke_certificate(ctx, cert_id, body.reason)

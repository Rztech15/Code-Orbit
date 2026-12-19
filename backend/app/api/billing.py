import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.admin import admin_ctx
from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.identity import Profile
from app.schemas import billing as s
from app.services import billing as svc
from app.services.admin import Ctx
from app.services.ratelimit import enforce

router = APIRouter(tags=["billing"])


@router.get("/plans", response_model=list[s.PlanOut])
def plans(db: Session = Depends(get_db)):
    """Public: prices are shown before sign-up."""
    return svc.list_plans(db)


@router.get("/billing/instructions", response_model=s.InstructionsOut)
def instructions(_: Profile = Depends(get_current_user)):
    return svc.instructions()


@router.post("/payments", response_model=s.PaymentOut, status_code=201)
def submit_payment(body: s.PaymentIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    enforce("payment_submit_user", str(user.id))
    return svc.submit_payment(db, user, body.plan_id, body.transaction_id, body.sender_number)


@router.get("/me/payments", response_model=list[s.PaymentOut])
def my_payments(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.my_payments(db, user)


@router.get("/me/subscription", response_model=s.SubscriptionOut)
def my_subscription(user: Profile = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.my_subscription(db, user)


admin = APIRouter(prefix="/admin", tags=["admin"])


@admin.get("/plans", response_model=list[s.PlanAdmin])
def admin_plans(ctx: Ctx = Depends(admin_ctx)):
    return svc.list_plans_admin(ctx)


@admin.post("/plans", response_model=s.PlanAdmin, status_code=201)
def create_plan(body: s.PlanIn, ctx: Ctx = Depends(admin_ctx)):
    return svc.create_plan(ctx, body.model_dump())


@admin.patch("/plans/{plan_id}", response_model=s.PlanAdmin)
def update_plan(plan_id: uuid.UUID, body: s.PlanPatch, ctx: Ctx = Depends(admin_ctx)):
    return svc.update_plan(ctx, plan_id, body.model_dump(exclude_unset=True))


@admin.get("/payments", response_model=list[s.AdminPaymentOut])
def admin_payments(status: str | None = Query(None, max_length=20), ctx: Ctx = Depends(admin_ctx)):
    return svc.list_payments(ctx, status)


@admin.post("/payments/{payment_id}/review", response_model=s.AdminPaymentOut)
def review_payment(payment_id: uuid.UUID, body: s.ReviewIn, ctx: Ctx = Depends(admin_ctx)):
    return svc.review_payment(ctx, payment_id, body.outcome, body.reason)

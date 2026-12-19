"""Plans, manual Easypaisa payments and subscriptions.

Money moves outside this system: the student sends it from the Easypaisa app, submits the
transaction id, and an admin checks it in the Easypaisa account before approving. Nothing here can
see the account, so no payment is ever approved automatically.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, conflict, not_found
from app.models.identity import Profile
from app.models.platform import Payment, Plan, Subscription
from app.services import admin_logic
from app.services import billing_logic as logic
from app.services.admin import Ctx, _audit, _commit, _need, _require_admin


def _now() -> datetime:
    return datetime.now(UTC)


def _invalid(message: str) -> AppError:
    return AppError(422, "validation_error", message)


def payments_configured() -> bool:
    return bool(settings.payment_easypaisa_number.strip())


# ---- plans ----


def list_plans(db: Session) -> list[Plan]:
    return list(db.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.price_minor)))


def create_plan(ctx: Ctx, data: dict) -> Plan:
    _require_admin(ctx)
    problem = logic.validate_plan(data["price_minor"], data["currency"], data["interval"])
    if problem:
        raise _invalid(problem)
    plan = Plan(**data)
    ctx.db.add(plan)
    ctx.db.flush()
    _audit(ctx, "create", "plan", plan.id, {"key": [None, plan.key], "price_minor": [None, plan.price_minor]})
    _commit(ctx)
    return plan


def list_plans_admin(ctx: Ctx) -> list[Plan]:
    _require_admin(ctx)
    return list(ctx.db.scalars(select(Plan).order_by(Plan.price_minor)))


def update_plan(ctx: Ctx, plan_id: uuid.UUID, changes: dict) -> Plan:
    """A new price applies to future payments only. Each payment keeps the amount it was made for."""
    _require_admin(ctx)
    plan = _need(ctx.db.get(Plan, plan_id))
    if "price_minor" in changes:
        problem = logic.validate_plan(changes["price_minor"], plan.currency, plan.interval)
        if problem:
            raise _invalid(problem)
    before = {k: getattr(plan, k) for k in changes}
    for k, v in changes.items():
        setattr(plan, k, v)
    _audit(ctx, "update", "plan", plan.id, admin_logic.make_diff(before, changes))
    _commit(ctx)
    return plan


# ---- instructions ----


def instructions() -> dict:
    on = payments_configured()
    steps = [
        "Choose a plan below.",
        f"Send the exact plan price from your Easypaisa app to {settings.payment_easypaisa_number}"
        + (f" ({settings.payment_account_title})." if settings.payment_account_title else "."),
        "Copy the transaction ID (TID) from the Easypaisa confirmation.",
        "Submit the TID here. We check it against our Easypaisa account, usually within a day.",
        "When it is approved your Premium access starts.",
    ] if on else []
    return {"available": on, "method": "Easypaisa", "account_number": settings.payment_easypaisa_number if on else "",
            "account_title": settings.payment_account_title if on else "", "support_whatsapp": settings.support_whatsapp,
            "support_email": settings.support_email, "steps": steps}


# ---- students ----


def _payment_view(payment: Payment, plan_name: str) -> dict:
    return {"id": payment.id, "plan_name": plan_name, "provider_reference": payment.provider_reference,
            "amount_minor": payment.amount_minor, "currency": payment.currency, "status": payment.status,
            "created_at": payment.created_at, "verified_at": payment.verified_at,
            "reason": (payment.raw_payload or {}).get("reason")}


def submit_payment(db: Session, user: Profile, plan_id: uuid.UUID, transaction_id: str, sender_number: str | None) -> dict:
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise not_found("Plan not found")
    txn = logic.normalize_transaction_id(transaction_id)
    if txn is None:
        raise _invalid("A transaction ID is 6 to 30 letters and numbers, as shown in your Easypaisa confirmation.")
    sender = None
    if sender_number:
        sender = logic.normalize_pk_mobile(sender_number)
        if sender is None:
            raise _invalid("Enter the sender's mobile number like 0300 1234567.")

    # Serialize this student's submissions so two tabs cannot exceed the pending limit.
    db.execute(select(Profile.id).where(Profile.id == user.id).with_for_update())
    pending = db.scalar(select(func.count(Payment.id)).where(
        Payment.user_id == user.id, Payment.status == logic.PENDING)) or 0
    problem = logic.can_submit_payment(plan.is_active, pending, payments_configured())
    if problem:
        code = "payments_unavailable" if not payments_configured() else "cannot_pay"
        raise AppError(503 if not payments_configured() else 409, code, problem)

    payment = Payment(user_id=user.id, plan_id=plan.id, provider=logic.PROVIDER, provider_reference=txn,
                      amount_minor=plan.price_minor, currency=plan.currency, status=logic.PENDING,
                      raw_payload={"sender_number": sender} if sender else None)
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("That transaction ID has already been submitted. If this is a mistake, contact support.") from None
    return _payment_view(payment, plan.name)


def my_payments(db: Session, user: Profile) -> list[dict]:
    rows = db.execute(select(Payment, Plan.name).join(Plan, Plan.id == Payment.plan_id)
                      .where(Payment.user_id == user.id).order_by(Payment.created_at.desc())).all()
    return [_payment_view(p, name) for p, name in rows]


def my_subscription(db: Session, user: Profile) -> dict:
    now = _now()
    row = db.execute(select(Subscription, Plan.name).join(Plan, Plan.id == Subscription.plan_id)
                     .where(Subscription.user_id == user.id, Subscription.status == "active")
                     .order_by(Subscription.expires_at.desc().nulls_first())).first()
    if row is None:
        return {"active": False, "plan_name": None, "expires_at": None}
    sub, name = row
    from app.services.learning_logic import subscription_is_active

    return {"active": subscription_is_active(sub.status, sub.expires_at, now), "plan_name": name, "expires_at": sub.expires_at}


# ---- admin: checking payments ----


def list_payments(ctx: Ctx, status: str | None) -> list[dict]:
    _require_admin(ctx)
    query = (select(Payment, Plan.name, Profile.display_name)
             .join(Plan, Plan.id == Payment.plan_id).join(Profile, Profile.id == Payment.user_id)
             .order_by(Payment.created_at))  # oldest first
    if status:
        query = query.where(Payment.status == status)
    return [{**_payment_view(p, plan_name), "user_id": p.user_id, "student_name": name,
             "sender_number": (p.raw_payload or {}).get("sender_number")}
            for p, plan_name, name in ctx.db.execute(query.limit(200))]


def review_payment(ctx: Ctx, payment_id: uuid.UUID, outcome: str, reason: str | None) -> dict:
    _require_admin(ctx)
    db = ctx.db
    payment = _need(db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update()))
    problem = logic.validate_review(payment.status, outcome, reason, payment.user_id == ctx.actor.id)
    if problem:
        raise AppError(409 if "already" in problem else 422, "cannot_review", problem)
    plan = db.get(Plan, payment.plan_id)
    now = _now()
    old = payment.status

    if outcome == logic.APPROVED:
        # One student's approvals run one at a time, so two payments cannot both extend the same period.
        db.execute(select(Profile.id).where(Profile.id == payment.user_id).with_for_update())
        current = db.scalar(select(Subscription).where(
            Subscription.user_id == payment.user_id, Subscription.status == "active",
            Subscription.expires_at > now).order_by(Subscription.expires_at.desc()))
        start, end = logic.subscription_period(now, current.expires_at if current else None, plan.interval)
        if current:
            current.expires_at, current.plan_id, subscription = end, plan.id, current
        else:
            subscription = Subscription(user_id=payment.user_id, plan_id=plan.id, status="active", starts_at=start, expires_at=end)
            db.add(subscription)
            db.flush()
        payment.subscription_id = subscription.id
    payment.status = outcome
    payment.verified_at, payment.reviewed_by = now, ctx.actor.id
    if outcome == logic.REJECTED:
        payment.raw_payload = {**(payment.raw_payload or {}), "reason": reason.strip()}
    _audit(ctx, "approve_payment" if outcome == logic.APPROVED else "reject_payment", "payment", payment.id,
           {**admin_logic.make_diff({"status": old}, {"status": outcome}), "amount_minor": [None, payment.amount_minor]})
    _commit(ctx)
    student = db.get(Profile, payment.user_id)
    return {**_payment_view(payment, plan.name), "user_id": payment.user_id, "student_name": student.display_name,
            "sender_number": (payment.raw_payload or {}).get("sender_number")}

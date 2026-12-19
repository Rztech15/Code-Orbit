"""Pure rules for manual payments and subscriptions. No database or web imports."""

import re
from datetime import datetime, timedelta

PROVIDER = "easypaisa_manual"
PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
INTERVAL_DAYS = {"month": 30, "year": 365}
MAX_PENDING_PER_USER = 2
CURRENCY = "PKR"

_TXN_RE = re.compile(r"^[A-Z0-9]{6,30}$")
_PK_MOBILE_RE = re.compile(r"^03[0-9]{9}$")


def normalize_transaction_id(raw: str) -> str | None:
    """Upper-case, no spaces or dashes. Returns None when it cannot be a transaction id.

    Only the shape is checked here. Whether the money really arrived is checked by a person in the
    Easypaisa app, because nothing here can see the account.
    """
    text = re.sub(r"[\s-]", "", raw).upper()
    return text if _TXN_RE.match(text) else None


def normalize_pk_mobile(raw: str) -> str | None:
    """Accepts 0300 1234567, 0300-1234567, +92 300 1234567 and 923001234567. Returns 03XXXXXXXXX."""
    digits = re.sub(r"[\s-]", "", raw)
    if digits.startswith("+92"):
        digits = "0" + digits[3:]
    elif digits.startswith("92") and len(digits) == 12:
        digits = "0" + digits[2:]
    return digits if _PK_MOBILE_RE.match(digits) else None


def validate_plan(price_minor: int, currency: str, interval: str | None) -> str | None:
    if price_minor < 100:
        return "The price must be at least 1.00."
    if price_minor % 100:
        return "Use whole rupees."  # Easypaisa transfers are checked by eye; fractions invite mistakes
    if currency != CURRENCY:
        return f"Only {CURRENCY} is supported."
    if interval not in INTERVAL_DAYS:
        return "Choose month or year."
    return None


def can_submit_payment(plan_active: bool, pending_count: int, payments_configured: bool) -> str | None:
    if not payments_configured:
        return "Payments are not available yet."
    if not plan_active:
        return "That plan is not available."
    if pending_count >= MAX_PENDING_PER_USER:
        return "You already have payments waiting to be checked. Wait for them to be reviewed."
    return None


def validate_review(status: str, outcome: str, reason: str | None, reviewer_is_payer: bool) -> str | None:
    if reviewer_is_payer:
        return "You cannot review your own payment."
    if status != PENDING:
        return "This payment has already been reviewed."
    if outcome not in (APPROVED, REJECTED):
        return "Choose approved or rejected."
    if outcome == REJECTED and not (reason or "").strip():
        return "Give the student a reason."
    return None


def subscription_period(now: datetime, current_expiry: datetime | None, interval: str) -> tuple[datetime, datetime]:
    """Returns (period_start, new_expiry). Paying while still subscribed adds time on to the end of
    the current period instead of wasting what is left."""
    days = timedelta(days=INTERVAL_DAYS[interval])
    start = current_expiry if current_expiry and current_expiry > now else now
    return start, start + days

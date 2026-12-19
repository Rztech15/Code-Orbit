from datetime import UTC, datetime, timedelta

import pytest

from app.services import billing_logic as bl

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize("raw,expected", [
    ("ab12cd34ef", "AB12CD34EF"), (" 1234 5678 90 ", "1234567890"), ("12-34-56-78", "12345678"),
    ("12345", None), ("", None), ("x" * 31, None), ("12345!", None), ("' OR 1=1 --", None), ("١٢٣٤٥٦٧٨", None),
])
def test_transaction_id(raw, expected):
    assert bl.normalize_transaction_id(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("03001234567", "03001234567"), ("0300 1234567", "03001234567"), ("0300-1234567", "03001234567"),
    ("+92 300 1234567", "03001234567"), ("923001234567", "03001234567"),
    ("0300123456", None), ("04001234567", None), ("+1 555 123 4567", None), ("", None), ("abc", None), ("٠٣٠٠١٢٣٤٥٦٧", None),
])
def test_pk_mobile(raw, expected):
    assert bl.normalize_pk_mobile(raw) == expected


def test_plan_validation():
    assert bl.validate_plan(150000, "PKR", "month") is None
    assert bl.validate_plan(150000, "PKR", "year") is None
    assert bl.validate_plan(50, "PKR", "month")      # under 1.00
    assert bl.validate_plan(150050, "PKR", "month")  # paisa
    assert bl.validate_plan(150000, "USD", "month")
    assert bl.validate_plan(150000, "PKR", None)
    assert bl.validate_plan(150000, "PKR", "week")


def test_payment_submission_limits():
    assert bl.can_submit_payment(True, 0, True) is None
    assert bl.can_submit_payment(True, 1, True) is None
    assert bl.can_submit_payment(True, 2, True)
    assert bl.can_submit_payment(False, 0, True)
    assert bl.can_submit_payment(True, 0, False)


def test_review_rules():
    ok = dict(status="pending", reviewer_is_payer=False)
    assert bl.validate_review(outcome="approved", reason=None, **ok) is None
    assert bl.validate_review(outcome="rejected", reason="No such transfer", **ok) is None
    assert bl.validate_review(outcome="rejected", reason=" ", **ok)
    assert bl.validate_review(outcome="refunded", reason="x", **ok)
    assert bl.validate_review(outcome="approved", reason=None, status="approved", reviewer_is_payer=False)
    assert bl.validate_review(outcome="approved", reason=None, status="pending", reviewer_is_payer=True)


def test_new_subscription_starts_now():
    start, end = bl.subscription_period(NOW, None, "month")
    assert start == NOW and end == NOW + timedelta(days=30)
    assert bl.subscription_period(NOW, None, "year")[1] == NOW + timedelta(days=365)


def test_lapsed_subscription_starts_now_not_in_the_past():
    start, end = bl.subscription_period(NOW, NOW - timedelta(days=5), "month")
    assert start == NOW and end == NOW + timedelta(days=30)


def test_paying_early_adds_to_the_remaining_time():
    expiry = NOW + timedelta(days=10)
    start, end = bl.subscription_period(NOW, expiry, "month")
    assert start == expiry and end == expiry + timedelta(days=30)

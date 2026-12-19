"""Pure rate-limit rules: which limits exist, how windows and keys work. No database or web imports."""

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    limit: int
    window_seconds: int


MIN, HOUR = 60, 3600

# Fixed windows: simple and cheap, and a client can burst up to twice the limit across a window edge.
# These are starting values to tune with real traffic.
RULES: dict[str, Rule] = {
    # Login is limited three ways: one guessing at one account from one place, one place trying many
    # accounts, and many places hammering one account. The per-account limit is high on purpose, so
    # an attacker cannot lock a real student out by typing wrong passwords for them.
    "login_ip_email": Rule(5, 15 * MIN),
    "login_ip": Rule(30, 15 * MIN),
    "login_email": Rule(20, HOUR),
    "register_ip": Rule(5, HOUR),
    "verify_email_ip": Rule(20, HOUR),
    "forgot_ip": Rule(5, HOUR),
    "forgot_email": Rule(3, HOUR),  # stops someone filling a person's inbox with reset emails
    "reset_ip": Rule(10, HOUR),
    "refresh_ip": Rule(60, 15 * MIN),
    "change_password_user": Rule(5, 15 * MIN),
    "certificate_verify_ip": Rule(30, 10 * MIN),
    "payment_submit_user": Rule(10, HOUR),
    "project_submit_user": Rule(20, HOUR),
}


def window_start(now_ts: int, window_seconds: int) -> int:
    return now_ts - now_ts % window_seconds


def retry_after(now_ts: int, window_seconds: int) -> int:
    """Seconds until the current window ends. Always at least 1."""
    return window_seconds - now_ts % window_seconds


def limiter_key(rule_name: str, *parts: str) -> str:
    """A fixed-length key, so no email address or IP is stored in the counter table."""
    material = "\x1f".join([rule_name, *(p.strip().lower() for p in parts)])
    return hashlib.sha256(material.encode()).hexdigest()


def is_limited(count: int, rule: Rule) -> bool:
    return count > rule.limit

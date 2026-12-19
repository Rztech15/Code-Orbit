"""Shared attempt counters in PostgreSQL, so limits hold across several API processes."""

import time
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.models.platform import RateLimitCounter
from app.services import ratelimit_logic as logic


def enforce(rule_name: str, *parts: str | None) -> None:
    """Counts this attempt and raises 429 once the limit is passed.

    The counter is written in its own short transaction, so an attempt still counts when the request
    that made it fails and rolls back (a wrong password, for instance).
    """
    if not settings.rate_limit_enabled:
        return
    rule = logic.RULES[rule_name]
    now = int(time.time())
    start = datetime.fromtimestamp(logic.window_start(now, rule.window_seconds), tz=UTC)
    key = logic.limiter_key(rule_name, *(p or "unknown" for p in parts))
    stmt = insert(RateLimitCounter).values(key=key, window_start=start, count=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[RateLimitCounter.key, RateLimitCounter.window_start],
        set_={"count": RateLimitCounter.count + 1},
    ).returning(RateLimitCounter.count)
    with SessionLocal() as session:
        count = session.execute(stmt).scalar_one()
        session.commit()
    if logic.is_limited(count, rule):
        wait = logic.retry_after(now, rule.window_seconds)
        raise AppError(429, "rate_limited", f"Too many attempts. Try again in {max(1, wait // 60)} minute(s).",
                       headers={"Retry-After": str(wait)})


def purge_old(db: Session, older_than_seconds: int = 2 * 86400) -> int:
    cutoff = datetime.fromtimestamp(time.time() - older_than_seconds, tz=UTC)
    result = db.execute(delete(RateLimitCounter).where(RateLimitCounter.window_start < cutoff))
    db.commit()
    return result.rowcount or 0

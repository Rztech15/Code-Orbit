"""Pure learning rules. No database or web imports, so they are fast to test."""

import uuid
from datetime import UTC, date, datetime, timedelta


def completion_percent(completed: int, total: int) -> int:
    """Whole-number percent, rounded down so 100 means truly finished."""
    if total <= 0:
        return 0
    return min(100, (completed * 100) // total)


def pick_resume_lesson(
    ordered_ids: list[uuid.UUID],
    completed_ids: set[uuid.UUID],
    last_completed_id: uuid.UUID | None,
) -> uuid.UUID | None:
    """Next lesson to open.

    The first incomplete lesson after the most recently completed one. If none follows it
    (the student skipped ahead earlier), the first incomplete lesson overall. None if all are done.
    """
    incomplete = [i for i in ordered_ids if i not in completed_ids]
    if not incomplete:
        return None
    if last_completed_id in ordered_ids:
        position = ordered_ids.index(last_completed_id)
        for lesson_id in ordered_ids[position + 1 :]:
            if lesson_id not in completed_ids:
                return lesson_id
    return incomplete[0]


def neighbours(ordered_ids: list[uuid.UUID], lesson_id: uuid.UUID) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """(previous, next) lesson ids within the course, or None at either end."""
    if lesson_id not in ordered_ids:
        return None, None
    i = ordered_ids.index(lesson_id)
    previous_id = ordered_ids[i - 1] if i > 0 else None
    next_id = ordered_ids[i + 1] if i + 1 < len(ordered_ids) else None
    return previous_id, next_id


def compute_streak(completion_days: set[date], today: date) -> int:
    """Consecutive days with at least one completed lesson, counted back from today.

    A streak stays alive if the student has not yet studied today but did yesterday.
    Days are UTC calendar days.
    """
    day = today if today in completion_days else today - timedelta(days=1)
    streak = 0
    while day in completion_days:
        streak += 1
        day -= timedelta(days=1)
    return streak


def subscription_is_active(status: str, expires_at: datetime | None, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    if status != "active":
        return False
    return expires_at is None or expires_at > now


def can_access_course(is_free: bool, has_active_subscription: bool) -> bool:
    """Free courses are open to every signed-in student. Others need an active subscription."""
    return is_free or has_active_subscription


def escape_like(term: str) -> str:
    """Escape LIKE wildcards so a search for '100%' matches literally (use with escape='\\')."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

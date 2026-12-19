import uuid
from datetime import UTC, date, datetime, timedelta

from app.services.learning_logic import (
    can_access_course,
    completion_percent,
    compute_streak,
    escape_like,
    neighbours,
    pick_resume_lesson,
    subscription_is_active,
)


def ids(n):
    return [uuid.uuid4() for _ in range(n)]


# ---- completion percent ----


def test_completion_percent_basics():
    assert completion_percent(0, 10) == 0
    assert completion_percent(5, 10) == 50
    assert completion_percent(10, 10) == 100


def test_completion_percent_rounds_down_so_100_means_finished():
    assert completion_percent(199, 200) == 99
    assert completion_percent(2, 3) == 66


def test_completion_percent_empty_course_and_overflow():
    assert completion_percent(0, 0) == 0
    assert completion_percent(12, 10) == 100  # never above 100


# ---- resume ----


def test_resume_new_student_starts_at_first_lesson():
    lessons = ids(4)
    assert pick_resume_lesson(lessons, set(), None) == lessons[0]


def test_resume_continues_after_last_completed():
    l = ids(5)
    assert pick_resume_lesson(l, {l[0], l[1]}, l[1]) == l[2]


def test_resume_after_skipping_ahead_uses_next_incomplete_after_last_completed():
    l = ids(5)
    # Student finished lesson 0 and jumped to finish lesson 3 last.
    assert pick_resume_lesson(l, {l[0], l[3]}, l[3]) == l[4]


def test_resume_wraps_to_first_incomplete_when_nothing_follows():
    l = ids(4)
    # Last completed was the final lesson, but lesson 1 was skipped.
    assert pick_resume_lesson(l, {l[0], l[2], l[3]}, l[3]) == l[1]


def test_resume_none_when_course_complete():
    l = ids(3)
    assert pick_resume_lesson(l, set(l), l[2]) is None


def test_resume_ignores_last_completed_that_was_unpublished():
    l = ids(3)
    removed = uuid.uuid4()
    assert pick_resume_lesson(l, {l[0]}, removed) == l[1]


def test_resume_empty_course():
    assert pick_resume_lesson([], set(), None) is None


# ---- previous / next ----


def test_neighbours_middle_and_ends():
    l = ids(3)
    assert neighbours(l, l[1]) == (l[0], l[2])
    assert neighbours(l, l[0]) == (None, l[1])
    assert neighbours(l, l[2]) == (l[1], None)


def test_neighbours_unknown_lesson():
    assert neighbours(ids(2), uuid.uuid4()) == (None, None)


# ---- streak ----

TODAY = date(2026, 12, 17)


def test_streak_zero_with_no_activity():
    assert compute_streak(set(), TODAY) == 0


def test_streak_counts_consecutive_days_including_today():
    days = {TODAY, TODAY - timedelta(days=1), TODAY - timedelta(days=2)}
    assert compute_streak(days, TODAY) == 3


def test_streak_survives_until_end_of_today_if_studied_yesterday():
    days = {TODAY - timedelta(days=1), TODAY - timedelta(days=2)}
    assert compute_streak(days, TODAY) == 2


def test_streak_resets_after_a_missed_day():
    days = {TODAY - timedelta(days=2), TODAY - timedelta(days=3)}
    assert compute_streak(days, TODAY) == 0


def test_streak_stops_at_gap():
    days = {TODAY, TODAY - timedelta(days=1), TODAY - timedelta(days=3)}
    assert compute_streak(days, TODAY) == 2


# ---- entitlement ----

NOW = datetime(2026, 12, 17, tzinfo=UTC)


def test_subscription_active_rules():
    assert subscription_is_active("active", NOW + timedelta(days=1), NOW)
    assert subscription_is_active("active", None, NOW)
    assert not subscription_is_active("active", NOW - timedelta(seconds=1), NOW)
    assert not subscription_is_active("active", NOW, NOW)  # expires exactly now: not active
    assert not subscription_is_active("cancelled", NOW + timedelta(days=30), NOW)
    assert not subscription_is_active("pending", None, NOW)


def test_course_access_rules():
    assert can_access_course(True, False)
    assert can_access_course(False, True)
    assert can_access_course(True, True)
    assert not can_access_course(False, False)


# ---- search escaping ----


def test_escape_like_neutralises_wildcards():
    assert escape_like("100%") == "100\\%"
    assert escape_like("a_b") == "a\\_b"
    assert escape_like("back\\slash") == "back\\\\slash"
    assert escape_like("plain") == "plain"

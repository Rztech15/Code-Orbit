"""Pure assessment rules: grading, scoring, timing, attempt limits, question validation.

No database or web imports. Answers use string ids:
  choice questions   -> a list of option ids (a bare string is accepted as one id)
  fill_blank         -> a string
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

CHOICE_ONE = ("single", "true_false")
CHOICE_MANY = ("multiple",)
FILL = ("fill_blank",)
LATE_GRACE_SECONDS = 10  # allowance for network delay when a timed quiz is submitted


@dataclass(frozen=True)
class GradableQuestion:
    id: str
    type: str
    points: int
    option_ids: frozenset[str] = frozenset()
    correct_option_ids: frozenset[str] = frozenset()
    accepted_answers: Mapping | None = None  # {"answers": [...], "case_sensitive": bool, "trim": bool}


@dataclass(frozen=True)
class QuestionResult:
    question_id: str
    correct: bool
    earned: int


@dataclass(frozen=True)
class AttemptScore:
    score: int
    max_score: int
    results: list[QuestionResult] = field(default_factory=list)


def _selected_ids(answer) -> set[str] | None:
    """Selected option ids, or None if the answer is not a usable choice answer."""
    if isinstance(answer, str):
        return {answer} if answer else set()
    if isinstance(answer, (list, tuple, set, frozenset)) and all(isinstance(a, str) for a in answer):
        return set(answer)
    return None


def _normalize(text: str, *, case_sensitive: bool, trim: bool) -> str:
    if trim:
        text = text.strip()
    return text if case_sensitive else text.casefold()


def is_correct(question: GradableQuestion, answer) -> bool:
    if question.type in CHOICE_ONE or question.type in CHOICE_MANY:
        selected = _selected_ids(answer)
        if not selected or not selected <= question.option_ids:
            return False  # nothing chosen, or an id that is not an option of this question
        if question.type in CHOICE_ONE:
            return len(selected) == 1 and selected == question.correct_option_ids
        return selected == question.correct_option_ids  # multiple select is all-or-nothing

    if question.type in FILL:
        if not isinstance(answer, str) or question.accepted_answers is None:
            return False
        rules = question.accepted_answers
        case_sensitive = bool(rules.get("case_sensitive", False))
        trim = bool(rules.get("trim", True))
        given = _normalize(answer, case_sensitive=case_sensitive, trim=trim)
        if given == "":
            return False
        accepted = {_normalize(a, case_sensitive=case_sensitive, trim=trim) for a in rules.get("answers", [])}
        return given in accepted

    return False


def score_attempt(questions: list[GradableQuestion], answers: Mapping[str, object]) -> AttemptScore:
    results: list[QuestionResult] = []
    score = 0
    for q in questions:
        ok = is_correct(q, answers.get(q.id))
        earned = q.points if ok else 0
        score += earned
        results.append(QuestionResult(q.id, ok, earned))
    return AttemptScore(score=score, max_score=sum(q.points for q in questions), results=results)


def percent(score: int, max_score: int) -> int:
    """Whole percent, rounded down."""
    if max_score <= 0:
        return 0
    return (score * 100) // max_score


def is_passed(score: int, max_score: int, pass_percent: int) -> bool:
    """Integer math so 69.99% never rounds up to a pass."""
    return max_score > 0 and score * 100 >= pass_percent * max_score


# ---- Timing and attempts ----


def attempt_deadline(started_at: datetime, time_limit_seconds: int | None) -> datetime | None:
    return None if not time_limit_seconds else started_at + timedelta(seconds=time_limit_seconds)


def is_past_deadline(now: datetime, deadline: datetime | None, grace_seconds: int = 0) -> bool:
    return deadline is not None and now > deadline + timedelta(seconds=grace_seconds)


def attempts_left(max_attempts: int | None, used: int) -> int | None:
    """None means unlimited."""
    return None if max_attempts is None else max(0, max_attempts - used)


# ---- Question definition checks (used when publishing; the admin API calls these in Phase 8) ----


def validate_question(
    qtype: str,
    prompt: str,
    points: int,
    options: list[tuple[str, bool]],
    accepted_answers: Mapping | None,
) -> list[str]:
    errors: list[str] = []
    if not prompt.strip():
        errors.append("Question text is empty")
    if points < 1:
        errors.append("Points must be at least 1")

    if qtype in CHOICE_ONE or qtype in CHOICE_MANY:
        if any(not text.strip() for text, _ in options):
            errors.append("An answer option is empty")
        correct = sum(1 for _, is_right in options if is_right)
        if qtype == "true_false":
            if len(options) != 2:
                errors.append("True/false needs exactly 2 options")
        elif len(options) < 2:
            errors.append("Needs at least 2 options")
        if qtype in CHOICE_ONE and correct != 1:
            errors.append("Needs exactly 1 correct option")
        if qtype in CHOICE_MANY and correct < 1:
            errors.append("Needs at least 1 correct option")
    elif qtype in FILL:
        answers = (accepted_answers or {}).get("answers", [])
        if not answers or any(not isinstance(a, str) or not a.strip() for a in answers):
            errors.append("Needs at least one non-empty accepted answer")
        if options:
            errors.append("Fill-in-the-blank questions have no options")
    else:
        errors.append(f"Unknown question type: {qtype}")
    return errors

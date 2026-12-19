from datetime import UTC, datetime, timedelta

import pytest

from app.services.assessment_logic import (
    GradableQuestion,
    attempt_deadline,
    attempts_left,
    is_correct,
    is_passed,
    is_past_deadline,
    percent,
    score_attempt,
    validate_question,
)


def single(qid="q1", correct="b", points=1, options=("a", "b", "c")):
    return GradableQuestion(qid, "single", points, frozenset(options), frozenset({correct}))


def multiple(qid="q2", correct=("a", "c"), points=2, options=("a", "b", "c", "d")):
    return GradableQuestion(qid, "multiple", points, frozenset(options), frozenset(correct))


def true_false(qid="q3", correct="t", points=1):
    return GradableQuestion(qid, "true_false", points, frozenset({"t", "f"}), frozenset({correct}))


def blank(qid="q4", answers=("print",), points=1, **rules):
    return GradableQuestion(qid, "fill_blank", points, accepted_answers={"answers": list(answers), **rules})


# ---- single choice / true-false ----


def test_single_correct_and_wrong():
    assert is_correct(single(), ["b"])
    assert not is_correct(single(), ["a"])


def test_single_accepts_bare_string_answer():
    assert is_correct(single(), "b")


def test_single_rejects_multiple_selections_even_if_correct_included():
    assert not is_correct(single(), ["a", "b"])


def test_unanswered_and_garbage_answers_are_wrong_not_errors():
    q = single()
    for bad in (None, [], "", 5, {"a": 1}, [1, 2], ["zzz"]):
        assert is_correct(q, bad) is False


def test_option_id_from_another_question_is_wrong():
    assert not is_correct(single(), ["not-an-option-of-this-question"])
    assert not is_correct(single(), ["b", "foreign"])


def test_true_false():
    assert is_correct(true_false(), ["t"])
    assert not is_correct(true_false(), ["f"])


# ---- multiple select ----


def test_multiple_requires_exact_set():
    q = multiple()
    assert is_correct(q, ["a", "c"])
    assert is_correct(q, ["c", "a"])  # order does not matter
    assert not is_correct(q, ["a"])  # missing one
    assert not is_correct(q, ["a", "c", "d"])  # extra one
    assert not is_correct(q, [])


def test_multiple_ignores_duplicates_in_answer():
    assert is_correct(multiple(), ["a", "a", "c"])


# ---- fill in the blank ----


def test_blank_default_is_case_insensitive_and_trims():
    q = blank()
    assert is_correct(q, "print")
    assert is_correct(q, "  PRINT  ")


def test_blank_case_sensitive_rule():
    q = blank(answers=("True",), case_sensitive=True)
    assert is_correct(q, "True")
    assert not is_correct(q, "true")


def test_blank_no_trim_rule():
    q = blank(trim=False)
    assert is_correct(q, "print")
    assert not is_correct(q, " print")


def test_blank_multiple_accepted_answers():
    q = blank(answers=("len", "length"))
    assert is_correct(q, "length") and is_correct(q, "len") and not is_correct(q, "size")


def test_blank_empty_or_non_string_is_wrong():
    q = blank()
    assert not is_correct(q, "")
    assert not is_correct(q, "   ")
    assert not is_correct(q, None)
    assert not is_correct(q, ["print"])


def test_blank_does_not_collapse_internal_whitespace():
    q = blank(answers=("x = 3",))
    assert is_correct(q, "x = 3")
    assert not is_correct(q, "x  =  3")


def test_unknown_question_type_is_never_correct():
    assert not is_correct(GradableQuestion("x", "essay", 1), "anything")


# ---- scoring ----


def test_score_attempt_totals_and_per_question_results():
    qs = [single(points=1), multiple(points=2), true_false(points=3), blank(points=4)]
    answers = {"q1": ["b"], "q2": ["a"], "q3": ["t"], "q4": "PRINT"}
    out = score_attempt(qs, answers)
    assert out.max_score == 10
    assert out.score == 1 + 0 + 3 + 4
    assert [(r.question_id, r.correct, r.earned) for r in out.results] == [
        ("q1", True, 1), ("q2", False, 0), ("q3", True, 3), ("q4", True, 4),
    ]


def test_unanswered_questions_score_zero_but_count_toward_max():
    out = score_attempt([single(), multiple()], {})
    assert out.score == 0 and out.max_score == 3


def test_answers_for_unknown_questions_are_ignored():
    out = score_attempt([single()], {"q1": ["b"], "ghost": ["x"]})
    assert out.score == 1 and len(out.results) == 1


def test_percent_rounds_down():
    assert percent(0, 0) == 0
    assert percent(2, 3) == 66
    assert percent(7, 7) == 100


def test_pass_threshold_is_exact():
    assert is_passed(7, 10, 70)
    assert not is_passed(6, 10, 70)
    assert not is_passed(699, 1000, 70)  # 69.9% must not round up to a pass
    assert is_passed(700, 1000, 70)
    assert is_passed(0, 10, 0)


def test_empty_quiz_never_passes():
    assert not is_passed(0, 0, 0)


# ---- timing and attempts ----

T0 = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def test_deadline_and_untimed_quiz():
    assert attempt_deadline(T0, 600) == T0 + timedelta(seconds=600)
    assert attempt_deadline(T0, None) is None
    assert attempt_deadline(T0, 0) is None


def test_past_deadline_respects_grace():
    deadline = T0 + timedelta(seconds=600)
    assert not is_past_deadline(deadline, deadline)
    assert is_past_deadline(deadline + timedelta(seconds=1), deadline)
    assert not is_past_deadline(deadline + timedelta(seconds=10), deadline, grace_seconds=10)
    assert is_past_deadline(deadline + timedelta(seconds=11), deadline, grace_seconds=10)
    assert not is_past_deadline(T0 + timedelta(days=30), None)


def test_attempts_left():
    assert attempts_left(None, 99) is None
    assert attempts_left(3, 0) == 3
    assert attempts_left(3, 2) == 1
    assert attempts_left(3, 3) == 0
    assert attempts_left(3, 5) == 0


# ---- question definition validation ----


def ok(*errors):
    return list(errors)


def test_valid_questions_have_no_errors():
    assert validate_question("single", "Q?", 1, [("a", True), ("b", False)], None) == []
    assert validate_question("multiple", "Q?", 2, [("a", True), ("b", True), ("c", False)], None) == []
    assert validate_question("true_false", "Q?", 1, [("True", True), ("False", False)], None) == []
    assert validate_question("fill_blank", "Q?", 1, [], {"answers": ["x"]}) == []


@pytest.mark.parametrize(
    "args, fragment",
    [
        (("single", "", 1, [("a", True), ("b", False)], None), "text is empty"),
        (("single", "Q", 0, [("a", True), ("b", False)], None), "Points"),
        (("single", "Q", 1, [("a", True)], None), "at least 2 options"),
        (("single", "Q", 1, [("a", True), ("b", True)], None), "exactly 1 correct"),
        (("single", "Q", 1, [("a", False), ("b", False)], None), "exactly 1 correct"),
        (("multiple", "Q", 1, [("a", False), ("b", False)], None), "at least 1 correct"),
        (("true_false", "Q", 1, [("T", True), ("F", False), ("M", False)], None), "exactly 2 options"),
        (("single", "Q", 1, [("a", True), (" ", False)], None), "option is empty"),
        (("fill_blank", "Q", 1, [], None), "accepted answer"),
        (("fill_blank", "Q", 1, [], {"answers": ["  "]}), "accepted answer"),
        (("fill_blank", "Q", 1, [("a", True)], {"answers": ["x"]}), "no options"),
        (("essay", "Q", 1, [], None), "Unknown question type"),
    ],
)
def test_invalid_definitions_are_reported(args, fragment):
    errors = validate_question(*args)
    assert any(fragment in e for e in errors), errors

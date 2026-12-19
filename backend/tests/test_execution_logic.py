from datetime import UTC, datetime, timedelta

import pytest

from app.services import execution_logic as x
from app.services import runner_signing as signing

# ---- limits ----


def test_default_limits_when_unspecified():
    assert x.clamp_limits() == x.DEFAULT_LIMITS


def test_limits_are_clamped_to_safe_range():
    high = x.clamp_limits(time_seconds=999, memory_mb=99999)
    assert high.time_seconds == x.MAX_LIMITS.time_seconds and high.memory_mb == x.MAX_LIMITS.memory_mb
    low = x.clamp_limits(time_seconds=0, memory_mb=1)
    assert low.time_seconds == x.MIN_LIMITS.time_seconds and low.memory_mb == x.MIN_LIMITS.memory_mb
    assert x.clamp_limits(time_seconds=-5).time_seconds == x.MIN_LIMITS.time_seconds


def test_output_limit_cannot_be_raised_by_staff_settings():
    assert x.clamp_limits(time_seconds=5, memory_mb=128).output_bytes == x.DEFAULT_LIMITS.output_bytes


# ---- submission validation ----


def test_valid_submissions():
    for lang in ("python", "cpp", "javascript"):
        assert x.validate_submission(lang, "print(1)", "") == []


@pytest.mark.parametrize("lang", ["html", "css"])
def test_browser_only_languages_are_not_run_on_the_server(lang):
    errors = x.validate_submission(lang, "<p>hi</p>")
    assert any("browser" in e for e in errors)


def test_unknown_language_rejected():
    assert any("Unsupported" in e for e in x.validate_submission("ruby", "puts 1"))
    assert any("Unsupported" in e for e in x.validate_submission("", "x"))


def test_empty_oversized_and_null_byte_code_rejected():
    assert any("empty" in e for e in x.validate_submission("python", "   \n"))
    assert any("larger" in e for e in x.validate_submission("python", "x" * (x.MAX_SOURCE_BYTES + 1)))
    assert any("larger" in e for e in x.validate_submission("python", "x", "y" * (x.MAX_STDIN_BYTES + 1)))
    assert any("null" in e for e in x.validate_submission("python", "a\x00b"))


def test_size_limit_counts_bytes_not_characters():
    multibyte = "é" * (x.MAX_SOURCE_BYTES // 2 + 1)  # 2 bytes each
    assert any("larger" in e for e in x.validate_submission("python", multibyte))


# ---- output comparison ----


def test_normalize_output():
    assert x.normalize_output("a  \r\nb\t\r\n\r\n") == "a\nb"
    assert x.normalize_output("") == ""
    assert x.normalize_output("\n\n") == ""


def test_matching_ignores_trailing_whitespace_and_line_endings_only():
    assert x.outputs_match("7\n", "7")
    assert x.outputs_match("1 2 \r\n3", "1 2\n3")
    assert not x.outputs_match("7", "8")
    assert not x.outputs_match(" 7", "7")  # leading space matters
    assert not x.outputs_match("a  b", "a b")  # inner spacing matters
    assert not x.outputs_match("7\n8", "7")


def test_truncate():
    assert x.truncate("short") == "short"
    cut = x.truncate("x" * 5000, 100)
    assert cut.startswith("x" * 100) and "cut at 100" in cut and len(cut) < 200


# ---- verdicts ----


def test_judge_test_ok_status():
    assert x.judge_test("ok", "7\n", "7") == x.ACCEPTED
    assert x.judge_test("ok", "8", "7") == x.WRONG_ANSWER


@pytest.mark.parametrize(
    "status, verdict",
    [
        ("compile_error", x.COMPILE_ERROR), ("runtime_error", x.RUNTIME_ERROR), ("time_limit", x.TIME_LIMIT),
        ("memory_limit", x.MEMORY_LIMIT), ("output_limit", x.OUTPUT_LIMIT), ("weird", x.INTERNAL_ERROR),
    ],
)
def test_judge_test_failure_statuses(status, verdict):
    # Output must not matter when the run itself failed, even if it happens to match.
    assert x.judge_test(status, "7", "7") == verdict


def test_judge_adhoc():
    assert x.judge_adhoc("ok") == x.RAN
    assert x.judge_adhoc("time_limit") == x.TIME_LIMIT
    assert x.judge_adhoc("???") == x.INTERNAL_ERROR


def test_overall_verdict():
    assert x.overall_verdict([x.ACCEPTED, x.ACCEPTED]) == x.ACCEPTED
    assert x.overall_verdict([x.ACCEPTED, x.WRONG_ANSWER, x.TIME_LIMIT]) == x.WRONG_ANSWER
    assert x.overall_verdict([x.COMPILE_ERROR, x.COMPILE_ERROR]) == x.COMPILE_ERROR
    assert x.overall_verdict([]) == x.INTERNAL_ERROR  # an exercise with no tests is never "accepted"


def test_score_counts_only_accepted_tests():
    assert x.score([1, 2, 3], [x.ACCEPTED, x.WRONG_ANSWER, x.ACCEPTED]) == (4, 6)
    assert x.score([1, 2], [x.RUNTIME_ERROR, x.TIME_LIMIT]) == (0, 3)
    assert x.score([], []) == (0, 0)


# ---- hidden test masking ----


def _present(hidden):
    return x.present_test_result(
        hidden=hidden, test_input="secret-in", expected="secret-out", verdict=x.WRONG_ANSWER,
        earned=0, points=2, stdout="user-out", stderr="oops",
    )


def test_hidden_tests_reveal_nothing_but_verdict_and_points():
    shown = _present(True)
    assert shown == {"verdict": x.WRONG_ANSWER, "points_earned": 0, "points": 2, "hidden": True}
    text = str(shown)
    for secret in ("secret-in", "secret-out", "user-out", "oops"):
        assert secret not in text


def test_visible_tests_show_input_expected_and_output():
    shown = _present(False)
    assert shown["input"] == "secret-in" and shown["expected_output"] == "secret-out"
    assert shown["your_output"] == "user-out" and shown["error_output"] == "oops"


# ---- rate limiting and stale jobs ----


def test_rate_limit_rules():
    kw = {"per_minute": 10, "max_active": 3}
    assert x.check_rate_limit(0, 0, **kw) is None
    assert x.check_rate_limit(9, 2, **kw) is None
    assert x.check_rate_limit(10, 0, **kw) == "rate_limited"
    assert x.check_rate_limit(0, 3, **kw) == "too_many_running"
    assert x.check_rate_limit(10, 3, **kw) == "too_many_running"  # active check wins


NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def test_stale_job_detection():
    assert not x.is_stale(None, NOW, 120)
    assert not x.is_stale(NOW - timedelta(seconds=120), NOW, 120)
    assert x.is_stale(NOW - timedelta(seconds=121), NOW, 120)


# ---- request signing ----

BODY = b'{"language":"python","source":"print(1)"}'


def test_signature_roundtrip():
    ts, sig = signing.sign("s" * 32, BODY, 1_000_000)
    assert signing.verify("s" * 32, BODY, ts, sig, now=1_000_000)


def test_signature_rejects_tampering_wrong_secret_and_missing_parts():
    ts, sig = signing.sign("s" * 32, BODY, 1_000_000)
    assert not signing.verify("s" * 32, BODY + b" ", ts, sig, now=1_000_000)
    assert not signing.verify("t" * 32, BODY, ts, sig, now=1_000_000)
    assert not signing.verify("s" * 32, BODY, ts, "", now=1_000_000)
    assert not signing.verify("s" * 32, BODY, "", sig, now=1_000_000)
    assert not signing.verify("", BODY, ts, sig, now=1_000_000)
    assert not signing.verify("s" * 32, BODY, "abc", sig, now=1_000_000)


def test_signature_rejects_replays_outside_the_clock_window():
    ts, sig = signing.sign("s" * 32, BODY, 1_000_000)
    assert signing.verify("s" * 32, BODY, ts, sig, now=1_000_000 + 60)
    assert not signing.verify("s" * 32, BODY, ts, sig, now=1_000_000 + 61)
    assert not signing.verify("s" * 32, BODY, ts, sig, now=1_000_000 - 61)


def test_timestamp_is_part_of_the_signature():
    _, sig = signing.sign("s" * 32, BODY, 1_000_000)
    assert not signing.verify("s" * 32, BODY, "1000001", sig, now=1_000_001)

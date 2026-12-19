"""Pure rules for code execution: limits, output comparison, verdicts, scoring, masking, rate limits.

No database, network or web imports. Nothing here runs code.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

# Languages the sandbox runs. HTML and CSS only render in the browser preview, never on the server.
EXECUTABLE_LANGUAGES = ("python", "cpp", "javascript")
BROWSER_ONLY_LANGUAGES = ("html", "css")

MAX_SOURCE_BYTES = 64 * 1024
MAX_STDIN_BYTES = 64 * 1024
STORED_OUTPUT_CHARS = 4000  # what we keep per stream per run

# Runner statuses (what the sandbox reports) and verdicts (what students see).
RUNNER_STATUSES = ("ok", "compile_error", "runtime_error", "time_limit", "memory_limit", "output_limit")
ACCEPTED = "accepted"
WRONG_ANSWER = "wrong_answer"
COMPILE_ERROR = "compile_error"
RUNTIME_ERROR = "runtime_error"
TIME_LIMIT = "time_limit"
MEMORY_LIMIT = "memory_limit"
OUTPUT_LIMIT = "output_limit"
INTERNAL_ERROR = "internal_error"
RAN = "ran"  # ad-hoc run with no expected output to compare


@dataclass(frozen=True)
class Limits:
    time_seconds: float
    memory_mb: int
    output_bytes: int


DEFAULT_LIMITS = Limits(time_seconds=2.0, memory_mb=256, output_bytes=64 * 1024)
MAX_LIMITS = Limits(time_seconds=10.0, memory_mb=512, output_bytes=256 * 1024)
MIN_LIMITS = Limits(time_seconds=0.5, memory_mb=32, output_bytes=1024)


def clamp_limits(time_seconds: float | None = None, memory_mb: int | None = None) -> Limits:
    """Staff-configured limits, forced into a safe range. Output size is fixed by us."""
    t = DEFAULT_LIMITS.time_seconds if time_seconds is None else time_seconds
    m = DEFAULT_LIMITS.memory_mb if memory_mb is None else memory_mb
    return Limits(
        time_seconds=min(max(t, MIN_LIMITS.time_seconds), MAX_LIMITS.time_seconds),
        memory_mb=min(max(m, MIN_LIMITS.memory_mb), MAX_LIMITS.memory_mb),
        output_bytes=DEFAULT_LIMITS.output_bytes,
    )


def validate_submission(language: str, source: str, stdin: str = "") -> list[str]:
    errors: list[str] = []
    if language in BROWSER_ONLY_LANGUAGES:
        errors.append(f"{language.upper()} runs in the browser preview, not on the server")
    elif language not in EXECUTABLE_LANGUAGES:
        errors.append(f"Unsupported language: {language}")
    if not source.strip():
        errors.append("Code is empty")
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        errors.append(f"Code is larger than {MAX_SOURCE_BYTES // 1024} KB")
    if len(stdin.encode("utf-8")) > MAX_STDIN_BYTES:
        errors.append(f"Input is larger than {MAX_STDIN_BYTES // 1024} KB")
    if "\x00" in source or "\x00" in stdin:
        errors.append("Code and input cannot contain null bytes")
    return errors


# ---- Output handling ----


def normalize_output(text: str) -> str:
    """Compare-friendly form: unified newlines, no trailing spaces on lines, no trailing blank lines."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip(" \t") for line in lines).rstrip("\n")


def outputs_match(actual: str, expected: str) -> bool:
    return normalize_output(actual) == normalize_output(expected)


def truncate(text: str, max_chars: int = STORED_OUTPUT_CHARS) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n... [output cut at {max_chars} characters]"


# ---- Verdicts and scoring ----

_STATUS_TO_VERDICT = {
    "compile_error": COMPILE_ERROR,
    "runtime_error": RUNTIME_ERROR,
    "time_limit": TIME_LIMIT,
    "memory_limit": MEMORY_LIMIT,
    "output_limit": OUTPUT_LIMIT,
}


def judge_test(runner_status: str, actual_stdout: str, expected_stdout: str) -> str:
    if runner_status == "ok":
        return ACCEPTED if outputs_match(actual_stdout, expected_stdout) else WRONG_ANSWER
    return _STATUS_TO_VERDICT.get(runner_status, INTERNAL_ERROR)


def judge_adhoc(runner_status: str) -> str:
    return RAN if runner_status == "ok" else _STATUS_TO_VERDICT.get(runner_status, INTERNAL_ERROR)


def overall_verdict(test_verdicts: list[str]) -> str:
    """Accepted only if every test is accepted; otherwise the first failing test decides."""
    if not test_verdicts:
        return INTERNAL_ERROR
    for verdict in test_verdicts:
        if verdict != ACCEPTED:
            return verdict
    return ACCEPTED


def score(points: list[int], verdicts: list[str]) -> tuple[int, int]:
    """(earned, maximum). Points count only for accepted tests."""
    earned = sum(p for p, v in zip(points, verdicts, strict=True) if v == ACCEPTED)
    return earned, sum(points)


def present_test_result(
    *, hidden: bool, test_input: str, expected: str, verdict: str, earned: int, points: int, stdout: str, stderr: str
) -> dict:
    """What a student may see. Hidden tests reveal the verdict and points only, never data."""
    base = {"verdict": verdict, "points_earned": earned, "points": points, "hidden": hidden}
    if hidden:
        return base
    return {**base, "input": test_input, "expected_output": expected, "your_output": stdout, "error_output": stderr}


# ---- Abuse protection and recovery ----


def check_rate_limit(
    recent_submissions: int, active_jobs: int, *, per_minute: int, max_active: int
) -> str | None:
    """Error code if the student must wait, else None."""
    if active_jobs >= max_active:
        return "too_many_running"
    if recent_submissions >= per_minute:
        return "rate_limited"
    return None


def is_stale(started_at: datetime | None, now: datetime, max_seconds: int) -> bool:
    """A job that has been 'running' too long, because its worker probably died."""
    return started_at is not None and now - started_at > timedelta(seconds=max_seconds)

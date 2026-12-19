"""Coding lab tests. Need PostgreSQL (see conftest.py). A fake runner stands in for the sandbox."""

from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from test_learning_api import make_course  # noqa: E402

from app.models.assessment import Exercise, TestCase  # noqa: E402
from app.models.platform import CodeSubmission  # noqa: E402
from app.services import execution as svc  # noqa: E402
from app.services.runner_client import RunnerError, RunResult  # noqa: E402


class FakeRunner:
    """Answers from a function of (language, source, stdin). Records every call."""

    def __init__(self, fn):
        self.fn, self.calls = fn, []

    def run(self, language, source, stdin, limits):
        self.calls.append((language, source, stdin, limits))
        return self.fn(language, source, stdin)


def ok(stdout="", ms=10):
    return RunResult("ok", stdout, "", 0, ms, 1000)


@pytest.fixture()
def runner_on(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "runner_url", "https://runner.test")
    monkeypatch.setattr(settings, "runner_secret", "s" * 40)


def make_exercise(db, tests=(("3\n4\n", "7", False, 1), ("10\n20\n", "30", True, 2)), **kw):
    course, lessons, _ = make_course(db, lessons=1)
    ex = Exercise(
        lesson_id=lessons[0].id, title="Sum", prompt="Add two numbers", language="python",
        starter_code="# code", status="published", **kw,
    )
    db.add(ex)
    db.flush()
    for inp, out, hidden, pts in tests:
        db.add(TestCase(exercise_id=ex.id, input=inp, expected_output=out, is_hidden=hidden, points=pts))
    db.commit()
    return course, ex


def enroll(client, course):
    assert client.post(f"/api/v1/courses/{course.id}/enroll").status_code == 201


def work_all(db, runner):
    while svc.run_worker_once(db, runner):
        pass


def sample_submit(client, ex, source="print(1)"):
    return client.post(f"/api/v1/exercises/{ex.id}/submissions", json={"source": source})


# ---- access and validation ----


def test_requires_login_enrollment_and_a_configured_runner(client, student_client, db, runner_on, monkeypatch):
    course, ex = make_exercise(db)
    assert client.post(f"/api/v1/exercises/{ex.id}/submissions", json={"source": "x"}).status_code == 401
    assert sample_submit(student_client, ex).status_code == 403  # not enrolled
    enroll(student_client, course)
    assert sample_submit(student_client, ex).status_code == 202

    from app.core.config import settings

    monkeypatch.setattr(settings, "runner_url", "")
    res = sample_submit(student_client, ex)
    assert res.status_code == 503 and res.json()["error"]["code"] == "execution_unavailable"


def test_draft_exercise_is_not_found(student_client, db, runner_on):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    ex.status = "draft"
    db.commit()
    assert student_client.get(f"/api/v1/exercises/{ex.id}").status_code == 404
    assert sample_submit(student_client, ex).status_code == 404


@pytest.mark.parametrize("payload", [{"source": ""}, {"source": "x" * 70_000}, {"source": "a\x00b"}])
def test_bad_source_is_rejected_before_queueing(student_client, db, runner_on, payload):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    res = student_client.post(f"/api/v1/exercises/{ex.id}/submissions", json=payload)
    assert res.status_code == 422
    assert db.query(CodeSubmission).filter_by(user_id=student_client.user_id).count() == 0


def test_adhoc_run_rejects_browser_only_and_unknown_languages(student_client, runner_on):
    for lang in ("html", "css", "ruby"):
        res = student_client.post("/api/v1/run", json={"language": lang, "source": "x"})
        assert res.status_code == 422, lang


def test_exercise_view_shows_samples_but_never_hidden_tests(student_client, db, runner_on):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    body = student_client.get(f"/api/v1/exercises/{ex.id}").json()
    assert body["sample_tests"] == [{"input": "3\n4\n", "expected_output": "7"}]
    assert body["hidden_test_count"] == 1
    assert "30" not in str(body) and "10\\n20" not in str(body)


# ---- grading through the worker ----


def solve(language, source, stdin):
    a, b = (int(x) for x in stdin.split())
    return ok(str(a + b) + "\n")


def test_correct_solution_is_accepted_and_hidden_test_is_masked(student_client, db, runner_on):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    sid = sample_submit(student_client, ex).json()["id"]
    assert student_client.get(f"/api/v1/submissions/{sid}").json()["status"] == "queued"

    work_all(db, FakeRunner(solve))
    body = student_client.get(f"/api/v1/submissions/{sid}").json()
    assert body["status"] == "completed" and body["verdict"] == "accepted"
    assert (body["score"], body["max_score"]) == (3, 3)
    visible, hidden = body["tests"]
    assert visible["input"] == "3\n4\n" and visible["your_output"].strip() == "7"
    assert hidden == {"verdict": "accepted", "points_earned": 2, "points": 2, "hidden": True,
                      "input": None, "expected_output": None, "your_output": None, "error_output": None}


def test_wrong_answer_scores_partial_points(student_client, db, runner_on):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    sid = sample_submit(student_client, ex).json()["id"]
    work_all(db, FakeRunner(lambda l, s, i: ok("7\n") if i.startswith("3") else ok("0\n")))
    body = student_client.get(f"/api/v1/submissions/{sid}").json()
    assert body["verdict"] == "wrong_answer" and (body["score"], body["max_score"]) == (1, 3)


def test_language_comes_from_the_exercise_not_the_request(student_client, db, runner_on):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    res = student_client.post(
        f"/api/v1/exercises/{ex.id}/submissions", json={"source": "int main(){}", "language": "cpp"}
    )
    runner = FakeRunner(solve)
    sid = res.json()["id"]
    work_all(db, runner)
    assert {c[0] for c in runner.calls} == {"python"}
    assert student_client.get(f"/api/v1/submissions/{sid}").json()["language"] == "python"


def test_compile_error_stops_after_the_first_run(student_client, db, runner_on):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    sid = sample_submit(student_client, ex).json()["id"]
    runner = FakeRunner(lambda l, s, i: RunResult("compile_error", "", "syntax error", 1, 5, 500))
    work_all(db, runner)
    assert len(runner.calls) == 1  # the second test did not trigger another compile
    body = student_client.get(f"/api/v1/submissions/{sid}").json()
    assert body["verdict"] == "compile_error" and body["score"] == 0
    assert all(t["verdict"] == "compile_error" for t in body["tests"])
    assert body["tests"][0]["error_output"] == "syntax error"
    assert body["tests"][1]["error_output"] is None  # hidden test shows no data


def test_time_limit_and_runtime_error_verdicts(student_client, db, runner_on):
    course, ex = make_exercise(db, tests=(("1 2", "3", False, 1),))
    enroll(student_client, course)
    for status, verdict in (("time_limit", "time_limit"), ("runtime_error", "runtime_error")):
        sid = sample_submit(student_client, ex).json()["id"]
        work_all(db, FakeRunner(lambda l, s, i, st=status: RunResult(st, "3", "", None, 2000, 1)))
        assert student_client.get(f"/api/v1/submissions/{sid}").json()["verdict"] == verdict


def test_runner_outage_becomes_a_failed_submission_not_a_crash(student_client, db, runner_on):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    sid = sample_submit(student_client, ex).json()["id"]

    def boom(*_):
        raise RunnerError("down")

    work_all(db, FakeRunner(boom))
    body = student_client.get(f"/api/v1/submissions/{sid}").json()
    assert body["status"] == "failed" and body["verdict"] == "internal_error"


def test_exercise_without_tests_is_never_accepted(student_client, db, runner_on):
    course, ex = make_exercise(db, tests=())
    enroll(student_client, course)
    sid = sample_submit(student_client, ex).json()["id"]
    work_all(db, FakeRunner(solve))
    body = student_client.get(f"/api/v1/submissions/{sid}").json()
    assert body["verdict"] == "internal_error" and body["status"] == "failed"


def test_adhoc_run_returns_output_and_has_no_grading(student_client, db, runner_on):
    sid = student_client.post("/api/v1/run", json={"language": "python", "source": "print(5)", "stdin": "hi"}).json()["id"]
    runner = FakeRunner(lambda l, s, i: ok("5\n"))
    work_all(db, runner)
    body = student_client.get(f"/api/v1/submissions/{sid}").json()
    assert body["verdict"] == "ran" and body["stdout"] == "5\n" and body["tests"] is None
    assert runner.calls[0][2] == "hi"


def test_huge_runner_output_is_truncated_before_storing(student_client, db, runner_on):
    sid = student_client.post("/api/v1/run", json={"source": "print(1)"}).json()["id"]
    work_all(db, FakeRunner(lambda l, s, i: ok("x" * 100_000)))
    assert len(student_client.get(f"/api/v1/submissions/{sid}").json()["stdout"]) < 5000


# ---- abuse protection ----


def test_rate_limit_per_minute(student_client, db, runner_on, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "execution_rate_per_minute", 3)
    monkeypatch.setattr(settings, "execution_max_active_jobs", 99)
    codes = [student_client.post("/api/v1/run", json={"source": "print(1)"}).status_code for _ in range(4)]
    assert codes == [202, 202, 202, 429]


def test_limit_on_jobs_running_at_once(student_client, db, runner_on, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "execution_max_active_jobs", 2)
    monkeypatch.setattr(settings, "execution_rate_per_minute", 99)
    codes = [student_client.post("/api/v1/run", json={"source": "print(1)"}).status_code for _ in range(3)]
    assert codes == [202, 202, 429]
    work_all(db, FakeRunner(lambda l, s, i: ok("1")))
    assert student_client.post("/api/v1/run", json={"source": "print(1)"}).status_code == 202


# ---- privacy ----


def test_other_students_cannot_read_my_submission(student_client, client_factory, db, runner_on):
    from test_assessment_api import other_student

    sid = student_client.post("/api/v1/run", json={"source": "print(1)"}).json()["id"]
    other = other_student(client_factory, db)
    assert other.get(f"/api/v1/submissions/{sid}").status_code == 404


# ---- queue behaviour ----


def test_each_job_is_claimed_once_oldest_first(student_client, db, runner_on, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "execution_max_active_jobs", 99)
    monkeypatch.setattr(settings, "execution_rate_per_minute", 99)
    ids = [student_client.post("/api/v1/run", json={"source": f"print({i})"}).json()["id"] for i in range(3)]
    first = svc.claim_next_job(db)
    second = svc.claim_next_job(db)
    assert str(first.submission_id) == ids[0] and str(second.submission_id) == ids[1]
    assert first.id != second.id and first.status == "running"


def test_stale_running_jobs_are_failed_so_students_are_not_stuck(student_client, db, runner_on):
    sid = student_client.post("/api/v1/run", json={"source": "print(1)"}).json()["id"]
    job = svc.claim_next_job(db)
    job.started_at = datetime.now(UTC) - timedelta(minutes=10)
    db.commit()
    assert svc.recover_stale_jobs(db) == 1
    body = student_client.get(f"/api/v1/submissions/{sid}").json()
    assert body["status"] == "failed" and body["verdict"] == "internal_error"
    assert svc.recover_stale_jobs(db) == 0


def test_submission_history_lists_only_my_submissions_for_the_exercise(student_client, db, runner_on):
    course, ex = make_exercise(db)
    enroll(student_client, course)
    sample_submit(student_client, ex)
    sample_submit(student_client, ex)
    student_client.post("/api/v1/run", json={"source": "print(1)"})  # ad-hoc: not in the exercise history
    assert len(student_client.get(f"/api/v1/exercises/{ex.id}/submissions").json()) == 2

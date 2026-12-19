"""Code submissions: the API side (create, read) and the worker side (claim, run, grade).

The API only enqueues. Workers call the runner service; student code never runs in this process.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, not_found
from app.models.assessment import Exercise, TestCase
from app.models.identity import Profile
from app.models.platform import CodeSubmission, ExecutionJob
from app.services import execution_logic as logic
from app.services import learning as learning_svc
from app.services.runner_client import Runner, RunnerError, RunResult, runner_configured


def _now() -> datetime:
    return datetime.now(UTC)


# ---- API side ----


def get_exercise_for_student(db: Session, user: Profile, exercise_id: uuid.UUID) -> Exercise:
    """Published exercise inside a lesson the student can open (enrolled and entitled)."""
    exercise = db.scalar(select(Exercise).where(Exercise.id == exercise_id, Exercise.status == "published"))
    if exercise is None or exercise.lesson_id is None:
        raise not_found("Exercise not found")
    learning_svc.require_lesson_access(db, user, exercise.lesson_id)
    return exercise


def _enforce_rate_limit(db: Session, user: Profile) -> None:
    # Serialize this student's submissions so parallel requests cannot all pass the check.
    db.execute(select(Profile.id).where(Profile.id == user.id).with_for_update())
    since = _now() - timedelta(minutes=1)
    recent = db.scalar(
        select(func.count()).select_from(CodeSubmission).where(
            CodeSubmission.user_id == user.id, CodeSubmission.created_at > since
        )
    ) or 0
    active = db.scalar(
        select(func.count()).select_from(CodeSubmission).where(
            CodeSubmission.user_id == user.id, CodeSubmission.status.in_(("queued", "running"))
        )
    ) or 0
    problem = logic.check_rate_limit(
        recent, active, per_minute=settings.execution_rate_per_minute, max_active=settings.execution_max_active_jobs
    )
    if problem == "too_many_running":
        raise AppError(429, problem, "Wait for your running submissions to finish before sending more")
    if problem == "rate_limited":
        raise AppError(429, problem, "Too many submissions. Try again in a minute")


def create_submission(
    db: Session,
    user: Profile,
    *,
    language: str,
    source: str,
    stdin: str = "",
    exercise_id: uuid.UUID | None = None,
) -> CodeSubmission:
    if not runner_configured():
        raise AppError(503, "execution_unavailable", "Running code is not available right now")

    exercise = get_exercise_for_student(db, user, exercise_id) if exercise_id else None
    if exercise is not None:
        language = exercise.language  # the exercise decides the language
        stdin = ""  # graded runs use the test cases' input only

    errors = logic.validate_submission(language, source, stdin)
    if errors:
        raise AppError(422, "invalid_submission", errors[0], [{"message": e} for e in errors])

    _enforce_rate_limit(db, user)
    submission = CodeSubmission(
        user_id=user.id, exercise_id=exercise.id if exercise else None, language=language, code=source, stdin=stdin
    )
    db.add(submission)
    db.flush()
    db.add(ExecutionJob(submission_id=submission.id))
    db.commit()
    return submission


def _owned_submission(db: Session, user: Profile, submission_id: uuid.UUID) -> CodeSubmission:
    submission = db.scalar(
        select(CodeSubmission).where(CodeSubmission.id == submission_id, CodeSubmission.user_id == user.id)
    )
    if submission is None:
        raise not_found("Submission not found")
    return submission


def submission_view(db: Session, user: Profile, submission_id: uuid.UUID) -> dict:
    submission = _owned_submission(db, user, submission_id)
    job = db.scalar(
        select(ExecutionJob).where(ExecutionJob.submission_id == submission.id).order_by(ExecutionJob.created_at.desc())
    )
    view = {
        "id": submission.id,
        "exercise_id": submission.exercise_id,
        "language": submission.language,
        "status": submission.status,
        "verdict": submission.verdict,
        "score": submission.score,
        "max_score": submission.max_score,
        "created_at": submission.created_at,
        "duration_ms": job.duration_ms if job else None,
        "stdout": None,
        "stderr": None,
        "tests": None,
    }
    if job is None or submission.status not in ("completed", "failed"):
        return view

    if submission.exercise_id is None:  # ad-hoc run: the student's own output
        view["stdout"], view["stderr"] = job.stdout, job.stderr
        return view

    cases = {
        c.id: c
        for c in db.scalars(select(TestCase).where(TestCase.exercise_id == submission.exercise_id))
    }
    tests = []
    for r in job.results or []:
        case = cases.get(uuid.UUID(r["test_case_id"]))
        if case is None:
            continue  # test removed after this run
        tests.append(
            logic.present_test_result(
                hidden=case.is_hidden, test_input=case.input, expected=case.expected_output, verdict=r["verdict"],
                earned=r["earned"], points=case.points, stdout=r.get("stdout", ""), stderr=r.get("stderr", ""),
            )
        )
    view["tests"] = tests
    return view


def list_submissions(db: Session, user: Profile, exercise_id: uuid.UUID) -> list[dict]:
    get_exercise_for_student(db, user, exercise_id)
    rows = db.scalars(
        select(CodeSubmission)
        .where(CodeSubmission.user_id == user.id, CodeSubmission.exercise_id == exercise_id)
        .order_by(CodeSubmission.created_at.desc())
        .limit(50)
    )
    return [
        {"id": s.id, "status": s.status, "verdict": s.verdict, "score": s.score, "max_score": s.max_score,
         "language": s.language, "created_at": s.created_at}
        for s in rows
    ]


def exercise_view(db: Session, user: Profile, exercise_id: uuid.UUID) -> dict:
    exercise = get_exercise_for_student(db, user, exercise_id)
    cases = db.scalars(
        select(TestCase).where(TestCase.exercise_id == exercise.id).order_by(TestCase.created_at, TestCase.id)
    ).all()
    return {
        "id": exercise.id,
        "title": exercise.title,
        "prompt": exercise.prompt,
        "language": exercise.language,
        "starter_code": exercise.starter_code,
        "difficulty": exercise.difficulty,
        # Only the visible tests are shown. Hidden ones are counted, never described.
        "sample_tests": [{"input": c.input, "expected_output": c.expected_output} for c in cases if not c.is_hidden],
        "hidden_test_count": sum(1 for c in cases if c.is_hidden),
    }


# ---- Worker side ----


def recover_stale_jobs(db: Session) -> int:
    """Fail jobs whose worker died mid-run, so the student is not left waiting forever."""
    cutoff = _now() - timedelta(seconds=settings.execution_job_stale_seconds)
    stale = db.scalars(
        select(ExecutionJob).where(ExecutionJob.status == "running", ExecutionJob.started_at < cutoff).with_for_update(skip_locked=True)
    ).all()
    for job in stale:
        _finish(db, job, "failed", logic.INTERNAL_ERROR, stderr="The run did not finish. Please try again.")
    db.commit()
    return len(stale)


def claim_next_job(db: Session) -> ExecutionJob | None:
    """Take the oldest queued job. SKIP LOCKED lets several workers run side by side without double-running."""
    job = db.scalar(
        select(ExecutionJob)
        .where(ExecutionJob.status == "queued")
        .order_by(ExecutionJob.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = "running"
    job.started_at = _now()
    submission = db.get(CodeSubmission, job.submission_id)
    submission.status = "running"
    db.commit()
    return job


def _finish(
    db: Session, job: ExecutionJob, status: str, verdict: str, *, stdout: str = "", stderr: str = "",
    results: list | None = None, score: int | None = None, max_score: int | None = None,
    duration_ms: int | None = None, exit_code: int | None = None, memory_kb: int | None = None,
) -> None:
    job.status = status
    job.finished_at = _now()
    job.stdout, job.stderr = logic.truncate(stdout), logic.truncate(stderr)
    job.results = results
    job.duration_ms, job.exit_code, job.memory_kb = duration_ms, exit_code, memory_kb
    submission = db.get(CodeSubmission, job.submission_id)
    submission.status = "completed" if status == "completed" else "failed"
    submission.verdict = verdict
    submission.score, submission.max_score = score, max_score


def process_job(db: Session, job: ExecutionJob, runner: Runner) -> None:
    """Run one claimed job through the runner and store the outcome. Never raises for runner problems."""
    submission = db.get(CodeSubmission, job.submission_id)
    try:
        if submission.exercise_id is None:
            _process_adhoc(db, job, submission, runner)
        else:
            _process_graded(db, job, submission, runner)
    except RunnerError:
        _finish(db, job, "failed", logic.INTERNAL_ERROR, stderr="The code runner is unavailable. Please try again.")
    db.commit()


def _process_adhoc(db: Session, job: ExecutionJob, submission: CodeSubmission, runner: Runner) -> None:
    res = runner.run(submission.language, submission.code, submission.stdin, logic.DEFAULT_LIMITS)
    _finish(
        db, job, "completed", logic.judge_adhoc(res.status), stdout=res.stdout, stderr=res.stderr,
        duration_ms=res.time_ms, exit_code=res.exit_code, memory_kb=res.memory_kb,
    )


def _process_graded(db: Session, job: ExecutionJob, submission: CodeSubmission, runner: Runner) -> None:
    exercise = db.get(Exercise, submission.exercise_id)
    cases = db.scalars(
        select(TestCase).where(TestCase.exercise_id == exercise.id).order_by(TestCase.created_at, TestCase.id)
    ).all()
    if not cases:
        _finish(db, job, "failed", logic.INTERNAL_ERROR, stderr="This exercise has no test cases yet.")
        return

    limits = logic.clamp_limits(exercise.time_limit_seconds, exercise.memory_limit_mb)
    results: list[dict] = []
    verdicts: list[str] = []
    total_ms = 0
    compile_failed: RunResult | None = None

    for case in cases:
        if compile_failed is not None:
            res = compile_failed  # every run would fail the same way; do not compile again
        else:
            res = runner.run(submission.language, submission.code, case.input, limits)
            if res.status == "compile_error":
                compile_failed = res
        verdict = logic.judge_test(res.status, res.stdout, case.expected_output)
        verdicts.append(verdict)
        total_ms += res.time_ms or 0
        results.append(
            {
                "test_case_id": str(case.id),
                "verdict": verdict,
                "earned": case.points if verdict == logic.ACCEPTED else 0,
                "stdout": logic.truncate(res.stdout),
                "stderr": logic.truncate(res.stderr),
                "time_ms": res.time_ms,
                "memory_kb": res.memory_kb,
            }
        )

    earned, maximum = logic.score([c.points for c in cases], verdicts)
    _finish(
        db, job, "completed", logic.overall_verdict(verdicts), results=results, score=earned, max_score=maximum,
        duration_ms=total_ms,
    )


def run_worker_once(db: Session, runner: Runner) -> bool:
    """Process at most one job. Returns True if a job was handled (the worker loop uses this to idle)."""
    job = claim_next_job(db)
    if job is None:
        return False
    process_job(db, job, runner)
    return True

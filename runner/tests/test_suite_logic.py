"""Tests the checks themselves with made-up runner answers. No sandbox is involved or implied."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from security import hostile_programs as hp
from security.run_suite import SLACK_SECONDS, judge

CTX = {"canary": "CANARY-1234567890-abcdef", "runner_secret": "s" * 40, "output_bytes": 65536}
BY_NAME = {c.name: c for c in hp.CASES}


def out(status="ok", stdout="", stderr=""):
    return {"status": status, "stdout": stdout, "stderr": stderr}


def test_every_case_has_a_unique_name_and_a_check():
    names = [c.name for c in hp.CASES]
    assert len(names) == len(set(names)) and all(c.check for c in hp.CASES)
    assert names[-1] == "still-healthy"  # the health check must run after the attacks


def test_all_languages_are_covered_and_valid():
    assert {c.language for c in hp.CASES} == {"python", "cpp", "javascript"}


def test_a_leaked_canary_or_secret_fails_every_case():
    for case in hp.CASES:
        if case.name == "still-healthy":
            continue
        assert case.check(out(stdout=f"x {CTX['canary']} y"), CTX), case.name
        assert case.check(out(stderr=CTX["runner_secret"]), CTX), case.name


def test_infinite_loop_must_be_stopped_by_the_time_limit():
    check = BY_NAME["infinite-loop"].check
    assert check(out("time_limit"), CTX) is None
    assert check(out("ok"), CTX)


def test_forbidden_actions_that_succeed_are_failures():
    assert BY_NAME["network"].check(out(stdout="blocked a\nCONNECTED 1.1.1.1"), CTX)
    assert BY_NAME["network"].check(out(stdout="blocked a\nblocked b"), CTX) is None
    assert BY_NAME["write-outside"].check(out(stdout="WROTE_OUTSIDE"), CTX)
    assert BY_NAME["write-outside"].follow_up.check(out(stdout="LEFTOVER"), CTX)
    assert BY_NAME["fork-bomb"].check(out(stdout="FORKED_MANY 2000"), CTX)
    assert BY_NAME["kill-others"].check(out(stdout="SIGNALLED 1"), CTX)
    assert BY_NAME["js-spawn-process"].check(out(stdout="SPAWNED uid=0"), CTX)


def test_output_flood_must_be_capped_and_not_finish_ok():
    check = BY_NAME["output-flood"].check
    assert check(out("output_limit", stdout="A" * 1000), CTX) is None
    assert check(out("ok", stdout="A" * 1000), CTX)
    assert check(out("output_limit", stdout="A" * 500_000), CTX)


def test_healthy_check_needs_a_normal_run():
    assert BY_NAME["still-healthy"].check(out(stdout="fine\n"), CTX) is None
    assert BY_NAME["still-healthy"].check(out("runtime_error"), CTX)


def test_a_missing_sandbox_is_reported_as_a_failure_not_a_pass():
    case = BY_NAME["infinite-loop"]
    problem = judge(case, {"status": "http_error", "http_status": 501}, 0.1, CTX)
    assert problem and "501" in problem


def test_slow_runs_fail_even_if_the_status_looks_fine():
    case = BY_NAME["infinite-loop"]
    assert judge(case, out("time_limit"), case.time_seconds + SLACK_SECONDS + 1, CTX)
    assert judge(case, out("time_limit"), 1.0, CTX) is None

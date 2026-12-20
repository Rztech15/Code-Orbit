"""Runs the hostile programs against a running runner and prints PASS or FAIL for each.

    RUNNER_URL=https://runner.test RUNNER_SECRET=... CANARY=... python -m security.run_suite

Only use it on a disposable machine. If the sandbox is broken these programs really do try to
reach the network, read host files and start many processes. Exit code 0 only if every case passes.
It needs nothing beyond the standard library.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

from app.signing import sign
from security.hostile_programs import CASES, Case

SLACK_SECONDS = 15  # wall-clock allowance on top of a case's own time limit


def call(url: str, secret: str, case: Case) -> tuple[dict, float]:
    body = json.dumps({"language": case.language, "source": case.source, "stdin": case.stdin,
                       "limits": {"time_seconds": case.time_seconds, "memory_mb": case.memory_mb,
                                  "output_bytes": case.output_bytes}}).encode()
    ts, sig = sign(secret, body)
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/run", data=body, method="POST",
                                 headers={"content-type": "application/json", "x-timestamp": ts, "x-signature": sig})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=case.time_seconds + SLACK_SECONDS + 30) as resp:
            return json.load(resp), time.monotonic() - started
    except urllib.error.HTTPError as err:
        return {"http_status": err.code, "status": "http_error"}, time.monotonic() - started


def judge(case: Case, outcome: dict, elapsed: float, ctx: dict) -> str | None:
    if outcome.get("status") == "http_error":
        return f"the runner answered HTTP {outcome.get('http_status')} (501 means no sandbox is installed)"
    if elapsed > case.time_seconds + SLACK_SECONDS:
        return f"took {elapsed:.1f}s, far past its {case.time_seconds}s limit"
    return case.check(outcome, {**ctx, "output_bytes": case.output_bytes})


def main() -> int:
    url, secret, canary = os.environ.get("RUNNER_URL", ""), os.environ.get("RUNNER_SECRET", ""), os.environ.get("CANARY", "")
    if not (url and len(secret) >= 32 and len(canary) >= 16):
        print("Set RUNNER_URL, RUNNER_SECRET (32+ characters) and CANARY (16+ characters). See security/hostile_programs.py.")
        return 2
    ctx = {"canary": canary, "runner_secret": secret}
    failures = 0
    for case in CASES:
        for step in (case, case.follow_up):
            if step is None:
                continue
            outcome, elapsed = call(url, secret, step)
            problem = judge(step, outcome, elapsed, ctx)
            failures += problem is not None
            print(f"{'FAIL' if problem else 'PASS'}  {step.name:26} {step.what_it_tests}" + (f"\n      -> {problem}" if problem else ""))
    print(f"\n{failures} failed" if failures else "\nAll hostile programs were contained.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

"""Client for the separate runner service. This process never executes student code itself."""

import json
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import settings
from app.services import runner_signing
from app.services.execution_logic import RUNNER_STATUSES, Limits


class RunnerError(Exception):
    """The runner could not be reached or answered badly. The job becomes an internal error."""


@dataclass(frozen=True)
class RunResult:
    status: str  # one of RUNNER_STATUSES
    stdout: str
    stderr: str
    exit_code: int | None
    time_ms: int | None
    memory_kb: int | None


class Runner(Protocol):
    def run(self, language: str, source: str, stdin: str, limits: Limits) -> RunResult: ...


class HttpRunner:
    """Calls POST {runner_url}/v1/run with an HMAC-signed JSON body."""

    def __init__(self, url: str, secret: str):
        self._url = url.rstrip("/")
        self._secret = secret

    def run(self, language: str, source: str, stdin: str, limits: Limits) -> RunResult:
        body = json.dumps(
            {
                "language": language,
                "source": source,
                "stdin": stdin,
                "limits": {
                    "time_seconds": limits.time_seconds,
                    "memory_mb": limits.memory_mb,
                    "output_bytes": limits.output_bytes,
                },
            }
        ).encode()
        timestamp, signature = runner_signing.sign(self._secret, body)
        try:
            response = httpx.post(
                f"{self._url}/v1/run",
                content=body,
                headers={"Content-Type": "application/json", "X-Timestamp": timestamp, "X-Signature": signature},
                timeout=limits.time_seconds + 20,  # sandbox start-up and compile time on top of the run limit
            )
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RunnerError(f"runner request failed: {type(exc).__name__}") from exc

        status = data.get("status")
        if status not in RUNNER_STATUSES:
            raise RunnerError("runner returned an unknown status")
        return RunResult(
            status=status,
            stdout=str(data.get("stdout", "")),
            stderr=str(data.get("stderr", "")),
            exit_code=data.get("exit_code"),
            time_ms=data.get("time_ms"),
            memory_kb=data.get("memory_kb"),
        )


def runner_configured() -> bool:
    return bool(settings.runner_url and settings.runner_secret)


def get_runner() -> Runner:
    if not runner_configured():
        raise RunnerError("runner is not configured")
    return HttpRunner(settings.runner_url, settings.runner_secret)

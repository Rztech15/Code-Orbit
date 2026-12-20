"""Runner service: the only component allowed to execute student code.

POST /v1/run  (signed with X-Timestamp and X-Signature, see signing.py)
It authenticates the caller, validates the request, and hands it to a sandbox backend.
"""

import json
import os

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from app.sandbox import RunRequest, load_backend
from app.signing import verify

SECRET = os.environ.get("RUNNER_SECRET", "")
BACKEND_NAME = os.environ.get("SANDBOX_BACKEND", "")
LANGUAGES = ("python", "cpp", "javascript")
MAX_BODY_BYTES = 256 * 1024

app = FastAPI(title="CodeOrbit runner", docs_url=None, redoc_url=None, openapi_url=None)
backend = load_backend(BACKEND_NAME)


class Limits(BaseModel):
    time_seconds: float = Field(ge=0.1, le=15)
    memory_mb: int = Field(ge=16, le=1024)
    output_bytes: int = Field(ge=256, le=1_048_576)


class RunIn(BaseModel):
    language: str
    source: str = Field(max_length=200_000)
    stdin: str = Field(default="", max_length=200_000)
    limits: Limits


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "sandbox": "ready" if backend else "not_configured"}


@app.post("/v1/run")
async def run(request: Request) -> dict:
    if len(SECRET) < 32:
        raise HTTPException(503, "runner secret is not configured")
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise HTTPException(413, "request too large")
    if not verify(SECRET, body, request.headers.get("x-timestamp", ""), request.headers.get("x-signature", "")):
        raise HTTPException(401, "invalid signature")

    try:
        data = RunIn.model_validate(json.loads(body))
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "invalid request") from exc
    if data.language not in LANGUAGES:
        raise HTTPException(422, "unsupported language")
    if backend is None:
        raise HTTPException(501, "no sandbox backend is configured")

    outcome = backend.run(
        RunRequest(
            language=data.language, source=data.source, stdin=data.stdin,
            time_seconds=data.limits.time_seconds, memory_mb=data.limits.memory_mb,
            output_bytes=data.limits.output_bytes,
        )
    )
    return {
        "status": outcome.status, "stdout": outcome.stdout, "stderr": outcome.stderr,
        "exit_code": outcome.exit_code, "time_ms": outcome.time_ms, "memory_kb": outcome.memory_kb,
    }

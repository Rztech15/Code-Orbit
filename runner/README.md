# CodeOrbit runner

The only service that may execute student code. It is deployed separately from the API, with no access
to the database or the API's secrets.

## Status
- Built: request signing, request validation, the sandbox interface.
- **Not built: the sandbox itself.** Until a backend is implemented and security-tested, `POST /v1/run`
  answers `501` and no code runs. See `docs/adr/003-code-execution-sandbox.md`.

## Contract
`POST /v1/run` with headers `X-Timestamp` and `X-Signature` (HMAC-SHA256 of `timestamp.body`, 60 second window).

Request:
```json
{"language": "python", "source": "print(1)", "stdin": "",
 "limits": {"time_seconds": 2.0, "memory_mb": 256, "output_bytes": 65536}}
```
Response:
```json
{"status": "ok", "stdout": "1\n", "stderr": "", "exit_code": 0, "time_ms": 18, "memory_kb": 9200}
```
`status` is one of `ok`, `compile_error`, `runtime_error`, `time_limit`, `memory_limit`, `output_limit`.

## Sandbox acceptance suite
`security/run_suite.py` sends hostile programs (fork bomb, network, host file reads, memory and output floods, compiler tricks) and fails if any is not contained. A sandbox backend may not be enabled until it passes. Run it only on a disposable machine. The checks are unit-tested (`pytest`), but the suite has never run against a real sandbox because none exists. Setup is described at the top of `security/hostile_programs.py`.

## Configuration
- `RUNNER_SECRET` (at least 32 characters, same value as the API's `RUNNER_SECRET`)
- `SANDBOX_BACKEND` (name of a registered backend; none exist yet)

## Run locally (without a sandbox)
```
cd runner && pip install fastapi uvicorn pydantic
RUNNER_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(48))") uvicorn app.main:app --port 9000
```
`app/signing.py` must stay identical to `backend/app/services/runner_signing.py`; a backend test checks this.

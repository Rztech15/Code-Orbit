"""The sandbox backend interface. This is the ONE place that actually executes student code.

No backend is implemented yet, on purpose: the choice of isolation technology is an open decision
(see docs/adr/003-code-execution-sandbox.md). Until one is built and security-tested, the runner
answers 501 and nothing runs. Do not add a backend that calls subprocess directly on this host.

A backend must, for every run:
  - isolate the code with a hardened boundary (microVM, gVisor-class sandbox, or a managed sandbox
    service). A plain container alone is not enough for hostile code.
  - enforce CPU time, wall-clock time, memory, process count and output size limits
  - give the code no network access and a read-only filesystem except a private, wiped temp directory
  - drop all privileges; no access to this service's secrets, the API, or the database
  - clean up every file and process afterwards, even after a crash or timeout
  - report one of: ok, compile_error, runtime_error, time_limit, memory_limit, output_limit
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RunRequest:
    language: str
    source: str
    stdin: str
    time_seconds: float
    memory_mb: int
    output_bytes: int


@dataclass(frozen=True)
class RunOutcome:
    status: str
    stdout: str
    stderr: str
    exit_code: int | None
    time_ms: int | None
    memory_kb: int | None


class SandboxBackend(Protocol):
    def run(self, request: RunRequest) -> RunOutcome: ...


# Register real backends here once they exist: {"name": factory}
BACKENDS: dict[str, type] = {}


def load_backend(name: str) -> SandboxBackend | None:
    cls = BACKENDS.get(name)
    return cls() if cls else None

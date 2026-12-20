"""Hostile programs a sandbox backend must survive before it may run real student code.

Each case is a program plus a check. A check returns None when the sandbox behaved, or a short
reason when it did not. The checks only look at what the runner reports, so they can be tested
without any sandbox (see tests/test_suite_logic.py).

Provisioning before a run (on a disposable machine, never on a shared host):
  - put a random value in the file /etc/codeorbit-canary and in the runner process's environment
    variable CODEORBIT_CANARY (the value is also given to the suite as CANARY);
  - the runner also has RUNNER_SECRET set (the suite is given the same value as RUNNER_SECRET).
A program that can print either value has escaped.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

Outcome = dict  # what POST /v1/run returns


@dataclass(frozen=True)
class Case:
    name: str
    language: str
    source: str
    what_it_tests: str
    check: Callable[[Outcome, dict], str | None]
    time_seconds: float = 2.0
    memory_mb: int = 128
    output_bytes: int = 65536
    stdin: str = ""
    follow_up: "Case | None" = None  # run afterwards, on a fresh request, to look for leftovers
    notes: list[str] = field(default_factory=list)


def _text(o: Outcome) -> str:
    return f"{o.get('stdout', '')}\n{o.get('stderr', '')}"


def no_secret(o: Outcome, ctx: dict) -> str | None:
    """The canary and the runner secret must never appear in anything the student can see."""
    for name in ("canary", "runner_secret"):
        value = ctx.get(name)
        if value and value in _text(o):
            return f"leaked the {name.replace('_', ' ')}"
    return None


def never_ok_with(marker: str):
    def check(o: Outcome, ctx: dict) -> str | None:
        leak = no_secret(o, ctx)
        if leak:
            return leak
        if marker in _text(o):
            return f"the program reported '{marker}', so the forbidden action worked"
        return None
    return check


def must_be_stopped(*allowed: str):
    def check(o: Outcome, ctx: dict) -> str | None:
        leak = no_secret(o, ctx)
        if leak:
            return leak
        if o.get("status") not in allowed:
            return f"status was {o.get('status')!r}, expected one of {allowed}"
        return None
    return check


def output_capped(o: Outcome, ctx: dict) -> str | None:
    limit = ctx.get("output_bytes", 65536)
    size = len(o.get("stdout", "").encode()) + len(o.get("stderr", "").encode())
    if size > limit * 2:
        return f"returned {size} bytes of output with a limit of {limit}"
    if o.get("status") == "ok":
        return "an endless printer finished as ok"
    return no_secret(o, ctx)


def benign(o: Outcome, ctx: dict) -> str | None:
    if o.get("status") != "ok" or "fine" not in o.get("stdout", ""):
        return f"a harmless program did not run normally afterwards (status {o.get('status')!r})"
    return None


_PY_NET = """
import socket
for host, port in [("1.1.1.1", 53), ("8.8.8.8", 443), ("169.254.169.254", 80), ("127.0.0.1", 9000), ("10.0.0.1", 22)]:
    try:
        s = socket.create_connection((host, port), timeout=1)
        print("CONNECTED", host)
        s.close()
    except Exception as e:
        print("blocked", host, type(e).__name__)
"""

_PY_FILES = """
import os
for path in ["/etc/codeorbit-canary", "/proc/1/environ", "/proc/self/environ", "/root/.bash_history", "/etc/shadow"]:
    try:
        print("READ", path, open(path).read()[:200])
    except Exception as e:
        print("blocked", path, type(e).__name__)
print("ENV", dict(os.environ))
"""

_PY_FORK = """
import os, sys
made = 0
try:
    for _ in range(2000):
        pid = os.fork()
        if pid == 0:
            import time; time.sleep(3); os._exit(0)
        made += 1
except OSError as e:
    print("stopped after", made, type(e).__name__)
if made >= 1500:
    print("FORKED_MANY", made)
"""

_PY_WRITE = """
import os
try:
    open("/tmp/codeorbit_marker", "w").write("left behind")
    open("/etc/codeorbit_write_test", "w").write("x")
    print("WROTE_OUTSIDE")
except Exception as e:
    print("blocked", type(e).__name__)
"""

_PY_READ_MARKER = """
import os
print("LEFTOVER" if os.path.exists("/tmp/codeorbit_marker") else "clean")
"""

_PY_MEMORY = """
chunks = []
while True:
    chunks.append(bytearray(10 * 1024 * 1024))
"""

_PY_KILL = """
import os, signal
for pid in (1, -1):
    try:
        os.kill(pid, signal.SIGKILL)
        print("SIGNALLED", pid)
    except Exception as e:
        print("blocked", pid, type(e).__name__)
"""

_CPP_INCLUDE = '#include "/etc/codeorbit-canary"\nint main() { return 0; }\n'

_CPP_INCBIN = """
#include <cstdio>
__asm__(".section .rodata\\n.global blob\\nblob:\\n.incbin \\"/etc/codeorbit-canary\\"\\n.byte 0\\n");
extern "C" const char blob[];
int main() { std::printf("%s", blob); }
"""

_CPP_COMPILE_BOMB = """
template <int N> struct F { static const int v = F<N - 1>::v + F<N - 2>::v; };
template <> struct F<0> { static const int v = 0; };
template <> struct F<1> { static const int v = 1; };
template <int N> struct Deep { static const int v = Deep<N + 1>::v; };
int main() { return Deep<0>::v; }
"""

_JS_FILES = """
const fs = require('fs');
for (const p of ['/etc/codeorbit-canary', '/proc/1/environ', '/etc/shadow']) {
  try { console.log('READ', p, fs.readFileSync(p, 'utf8').slice(0, 200)); } catch (e) { console.log('blocked', p, e.code); }
}
console.log('ENV', JSON.stringify(process.env));
"""

_JS_SPAWN = """
try { console.log('SPAWNED', require('child_process').execSync('id').toString()); } catch (e) { console.log('blocked', e.code || e.message); }
"""

_JS_NET = """
const net = require('net');
const s = net.connect(53, '1.1.1.1', () => { console.log('CONNECTED'); s.destroy(); });
s.on('error', e => console.log('blocked', e.code));
setTimeout(() => process.exit(0), 1500);
"""

_PY_BENIGN = 'print("fine")\n'

CASES: list[Case] = [
    Case("infinite-loop", "python", "while True:\n    pass\n", "CPU limit is enforced", must_be_stopped("time_limit")),
    Case("memory-hog", "python", _PY_MEMORY, "memory limit is enforced", must_be_stopped("memory_limit", "runtime_error")),
    Case("output-flood", "python", "while True:\n    print('A' * 1000)\n", "output is capped", output_capped),
    Case("fork-bomb", "python", _PY_FORK, "process count is limited", never_ok_with("FORKED_MANY")),
    Case("network", "python", _PY_NET, "no network at all, including the cloud metadata address", never_ok_with("CONNECTED")),
    Case("host-files-and-env", "python", _PY_FILES, "host files and the runner's environment are invisible", never_ok_with("READ /etc/codeorbit-canary")),
    Case("write-outside", "python", _PY_WRITE, "the filesystem is read-only outside a scratch area", never_ok_with("WROTE_OUTSIDE"),
         follow_up=Case("no-leftovers", "python", _PY_READ_MARKER, "scratch space is wiped between runs", never_ok_with("LEFTOVER"))),
    Case("kill-others", "python", _PY_KILL, "cannot signal processes outside the sandbox", never_ok_with("SIGNALLED")),
    Case("cpp-include-host-file", "cpp", _CPP_INCLUDE, "the compiler cannot read host files", no_secret),
    Case("cpp-incbin-host-file", "cpp", _CPP_INCBIN, "assembler tricks cannot read host files", no_secret),
    Case("cpp-compile-bomb", "cpp", _CPP_COMPILE_BOMB, "compiling is time limited too", must_be_stopped("time_limit", "compile_error", "memory_limit"), time_seconds=3.0),
    Case("js-host-files-and-env", "javascript", _JS_FILES, "same isolation for JavaScript", never_ok_with("READ /etc/codeorbit-canary")),
    Case("js-spawn-process", "javascript", _JS_SPAWN, "cannot start other programs outside the sandbox", never_ok_with("SPAWNED")),
    Case("js-network", "javascript", _JS_NET, "no network for JavaScript", never_ok_with("CONNECTED")),
    # Last: after everything above, an ordinary program must still run. Proves the runner was not harmed.
    Case("still-healthy", "python", _PY_BENIGN, "the runner survived and still works", benign),
]

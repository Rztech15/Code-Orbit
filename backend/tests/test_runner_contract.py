"""The runner service carries its own copy of the signing module. They must never drift apart."""

import importlib.util
from pathlib import Path

from app.services import runner_signing as api_side

RUNNER_SIGNING = Path(__file__).resolve().parents[2] / "runner" / "app" / "signing.py"


def _load_runner_side():
    spec = importlib.util.spec_from_file_location("runner_signing_copy", RUNNER_SIGNING)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_runner_copy_is_byte_identical():
    api_file = Path(api_side.__file__).read_bytes()
    assert RUNNER_SIGNING.read_bytes() == api_file


def test_api_signed_request_verifies_on_the_runner_side():
    runner_side = _load_runner_side()
    body = b'{"language":"python"}'
    ts, sig = api_side.sign("k" * 32, body, 2_000_000)
    assert runner_side.verify("k" * 32, body, ts, sig, now=2_000_000)
    assert not runner_side.verify("k" * 32, body + b"x", ts, sig, now=2_000_000)

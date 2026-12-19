"""Request signing between the API and the runner service (HMAC-SHA256 over timestamp and body).

Keep this file identical to runner/app/signing.py. A test compares their behaviour.
Only the standard library is used so both services can carry it unchanged.
"""

import hashlib
import hmac
import time

MAX_CLOCK_SKEW_SECONDS = 60


def sign(secret: str, body: bytes, timestamp: int | None = None) -> tuple[str, str]:
    """Return (timestamp, signature) to send as X-Timestamp and X-Signature."""
    ts = str(int(time.time()) if timestamp is None else timestamp)
    digest = hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return ts, digest


def verify(secret: str, body: bytes, timestamp: str, signature: str, now: int | None = None) -> bool:
    if not secret or not timestamp or not signature:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    current = int(time.time()) if now is None else now
    if abs(current - ts) > MAX_CLOCK_SKEW_SECONDS:
        return False  # too old or from the future: blocks replays of captured requests
    _, expected = sign(secret, body, ts)
    return hmac.compare_digest(expected, signature)

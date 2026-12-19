"""HTTP-level protections: real client address, CSRF origin check, security headers, body size limit.

Everything here is plain Python and ASGI, with no FastAPI import, so it can be tested directly.
"""

import ipaddress
import json
from collections.abc import Iterable
from urllib.parse import urlsplit

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
AUTH_COOKIES = ("access_token=", "refresh_token=")


# ---- client address ----


def client_ip(peer: str | None, forwarded_for: str | None, trusted_proxies: int) -> str | None:
    """The address of the person making the request.

    Behind N trusted proxies the connection comes from the last proxy, and X-Forwarded-For lists
    the client followed by the earlier proxies. Anything a client writes into that header sits to
    the left of what our own proxies add, so only the entry just before our N proxies is trusted.
    With trusted_proxies = 0 the header is ignored entirely, because anyone can send it.
    """
    if trusted_proxies <= 0 or not forwarded_for or not peer:
        return peer
    chain = [h.strip() for h in forwarded_for.split(",") if h.strip()] + [peer]
    if len(chain) < trusted_proxies + 1:
        return peer  # fewer hops than proxies we expect: the header cannot be trusted
    candidate = chain[-(trusted_proxies + 1)]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return peer


# ---- CSRF ----


def _origin_of(url: str) -> str | None:
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def normalize_origins(origins: Iterable[str]) -> frozenset[str]:
    return frozenset(o for o in (_origin_of(x) for x in origins) if o)


def csrf_violation(
    method: str, origin: str | None, referer: str | None, allowed: frozenset[str],
    has_auth_cookie: bool, has_bearer: bool,
) -> str | None:
    """Defence in depth on top of SameSite cookies. Browsers always send Origin (or Referer) on a
    cross-site write, so a write that names a site we do not trust is refused. A write with
    neither header is refused only when it relies on cookie sign-in, because that is the only way a
    forged browser request could act as the user.
    """
    if method.upper() in SAFE_METHODS or has_bearer:
        return None
    if origin is not None:
        return None if origin.lower() in allowed else "Request origin is not allowed"
    if referer:
        ref = _origin_of(referer)
        return None if ref in allowed else "Request origin is not allowed"
    return "Missing Origin header" if has_auth_cookie else None


# ---- headers ----


def security_headers(production_like: bool) -> dict[str, str]:
    headers = {
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "referrer-policy": "no-referrer",
        "cross-origin-resource-policy": "same-site",
        "permissions-policy": "camera=(), microphone=(), geolocation=()",
        # This server only returns JSON. Nothing from it should ever be rendered or framed.
        "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
        "cache-control": "no-store",
    }
    if production_like:
        headers["strict-transport-security"] = "max-age=63072000; includeSubDomains"
    return headers


# ---- ASGI middleware ----


def _json_body(code: str, message: str) -> bytes:
    return json.dumps({"error": {"code": code, "message": message}}).encode()


async def _respond(send, status: int, code: str, message: str) -> None:
    body = _json_body(code, message)
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def _header(scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1")
    return None


class SecurityHeadersMiddleware:
    def __init__(self, app, production_like: bool = False):
        self.app = app
        self.extra = [(k.encode(), v.encode()) for k, v in security_headers(production_like).items()]

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                present = {k.lower() for k, _ in message.get("headers", [])}
                message = {**message, "headers": list(message.get("headers", [])) +
                           [(k, v) for k, v in self.extra if k not in present]}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class CsrfMiddleware:
    def __init__(self, app, allowed_origins: Iterable[str]):
        self.app = app
        self.allowed = normalize_origins(allowed_origins)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cookie = (_header(scope, b"cookie") or "")
        auth = (_header(scope, b"authorization") or "").lower()
        problem = csrf_violation(
            scope["method"], _header(scope, b"origin"), _header(scope, b"referer"), self.allowed,
            has_auth_cookie=any(c in cookie for c in AUTH_COOKIES), has_bearer=auth.startswith("bearer "),
        )
        if problem:
            return await _respond(send, 403, "csrf_blocked", problem)
        await self.app(scope, receive, send)


class BodyLimitMiddleware:
    """Rejects request bodies over max_bytes, whether or not the client declares a length."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        declared = _header(scope, b"content-length")
        if declared is not None:
            try:
                too_big = int(declared) > self.max_bytes
            except ValueError:
                return await _respond(send, 400, "bad_request", "Invalid Content-Length")
            if too_big:
                return await _respond(send, 413, "payload_too_large", "The request is too large")

        seen = 0
        response_started = False

        async def counting_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    raise _TooLarge()
            return message

        async def tracking_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except _TooLarge:
            if not response_started:
                await _respond(send, 413, "payload_too_large", "The request is too large")


class _TooLarge(Exception):
    pass


def request_ip(request, trusted_proxies: int) -> str | None:
    """client_ip for a Starlette/FastAPI request."""
    peer = request.client.host if request.client else None
    return client_ip(peer, request.headers.get("x-forwarded-for"), trusted_proxies)

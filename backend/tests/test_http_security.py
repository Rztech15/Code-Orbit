import asyncio

import pytest

from app.core import http_security as hs

ALLOWED = hs.normalize_origins(["http://localhost:5173", "https://app.codeorbit.example/"])


# ---- client address ----


def test_forwarded_header_is_ignored_without_trusted_proxies():
    assert hs.client_ip("10.0.0.1", "6.6.6.6", 0) == "10.0.0.1"


def test_one_trusted_proxy_uses_the_address_it_saw():
    assert hs.client_ip("10.0.0.1", "203.0.113.9", 1) == "203.0.113.9"


def test_spoofed_entries_to_the_left_are_ignored():
    # The client claims to be 6.6.6.6; our proxy appended the real address after it.
    assert hs.client_ip("10.0.0.1", "6.6.6.6, 203.0.113.9", 1) == "203.0.113.9"


def test_two_trusted_proxies():
    assert hs.client_ip("10.0.0.2", "203.0.113.9, 10.0.0.1", 2) == "203.0.113.9"
    assert hs.client_ip("10.0.0.2", "6.6.6.6, 203.0.113.9, 10.0.0.1", 2) == "203.0.113.9"


@pytest.mark.parametrize("header", [None, "", "not-an-ip", "203.0.113.9, garbage"])
def test_missing_or_garbage_header_falls_back_to_the_connection(header):
    assert hs.client_ip("10.0.0.1", header, 1) in ("10.0.0.1", "203.0.113.9")
    if header in (None, "", "not-an-ip"):
        assert hs.client_ip("10.0.0.1", header, 1) == "10.0.0.1"


def test_too_few_hops_falls_back():
    assert hs.client_ip("10.0.0.2", "203.0.113.9", 2) == "10.0.0.2"


def test_ipv6_is_normalized():
    assert hs.client_ip("10.0.0.1", "2001:DB8:0:0:0:0:0:1", 1) == "2001:db8::1"


# ---- CSRF ----


def check(method="POST", origin=None, referer=None, cookie=True, bearer=False):
    return hs.csrf_violation(method, origin, referer, ALLOWED, cookie, bearer)


def test_reads_are_never_blocked():
    assert check("GET", origin="https://evil.example") is None
    assert check("OPTIONS", origin="https://evil.example") is None


def test_own_frontend_is_allowed():
    assert check(origin="http://localhost:5173") is None
    assert check(origin="https://APP.codeorbit.example") is None


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost:5174", "https://app.codeorbit.example.evil.com",
                                    "http://app.codeorbit.example"])
def test_other_origins_are_blocked(origin):
    assert check(origin=origin)


def test_referer_is_used_when_origin_is_missing():
    assert check(referer="http://localhost:5173/login") is None
    assert check(referer="https://evil.example/page")
    assert check(referer="garbage")


def test_cookie_write_without_origin_or_referer_is_blocked():
    assert check(origin=None, referer=None, cookie=True)


def test_scripts_and_curl_without_cookies_still_work():
    assert check(origin=None, referer=None, cookie=False) is None


def test_bearer_requests_are_not_cookie_forgeries():
    assert check(origin=None, cookie=True, bearer=True) is None


# ---- headers ----


def test_security_headers():
    dev = hs.security_headers(False)
    assert dev["x-frame-options"] == "DENY" and dev["x-content-type-options"] == "nosniff"
    assert "strict-transport-security" not in dev
    assert "max-age" in hs.security_headers(True)["strict-transport-security"]


# ---- ASGI middleware ----


async def run(app, method="POST", headers=(), body_chunks=(b"",)):
    scope = {"type": "http", "method": method, "path": "/x", "headers": [(k.lower().encode(), v.encode()) for k, v in headers]}
    chunks = list(body_chunks)
    sent = []

    async def receive():
        if chunks:
            chunk = chunks.pop(0)
            return {"type": "http.request", "body": chunk, "more_body": bool(chunks)}
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    return start["status"], dict(start["headers"]), b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


async def ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})


async def reading_app(scope, receive, send):
    while (await receive()).get("more_body"):
        pass
    await ok_app(scope, receive, send)


def go(coro):
    return asyncio.run(coro)


def test_security_headers_are_added_without_overwriting():
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"cache-control", b"max-age=60")]})
        await send({"type": "http.response.body", "body": b""})

    status, headers, _ = go(run(hs.SecurityHeadersMiddleware(app, True), "GET"))
    assert headers[b"x-frame-options"] == b"DENY" and b"strict-transport-security" in headers
    assert headers[b"cache-control"] == b"max-age=60"


def test_csrf_middleware_blocks_with_the_standard_error_shape():
    app = hs.CsrfMiddleware(ok_app, ["http://localhost:5173"])
    status, _, body = go(run(app, headers=[("origin", "https://evil.example"), ("cookie", "access_token=abc")]))
    assert status == 403 and b'"csrf_blocked"' in body
    assert go(run(app, headers=[("origin", "http://localhost:5173"), ("cookie", "access_token=abc")]))[0] == 200
    assert go(run(app, headers=[("cookie", "refresh_token=abc")]))[0] == 403
    assert go(run(app, headers=[("cookie", "theme=dark")]))[0] == 200
    assert go(run(app, headers=[("authorization", "Bearer x"), ("cookie", "access_token=abc")]))[0] == 200
    assert go(run(app, "GET", headers=[("origin", "https://evil.example")]))[0] == 200


def test_body_limit_rejects_declared_oversize_without_reading():
    app = hs.BodyLimitMiddleware(ok_app, 100)
    status, _, body = go(run(app, headers=[("content-length", "101")]))
    assert status == 413 and b"payload_too_large" in body
    assert go(run(app, headers=[("content-length", "100")], body_chunks=(b"x" * 100,)))[0] == 200
    assert go(run(app, headers=[("content-length", "abc")]))[0] == 400


def test_body_limit_stops_undeclared_streams():
    app = hs.BodyLimitMiddleware(reading_app, 100)
    status, _, _ = go(run(app, body_chunks=(b"x" * 60, b"x" * 60)))  # no content-length header
    assert status == 413
    assert go(run(app, body_chunks=(b"x" * 50, b"x" * 50)))[0] == 200


def test_non_http_scopes_pass_through():
    called = []

    async def app(scope, receive, send):
        called.append(scope["type"])

    for mw in (hs.SecurityHeadersMiddleware(app), hs.CsrfMiddleware(app, []), hs.BodyLimitMiddleware(app, 1)):
        go(mw({"type": "lifespan"}, None, None))
    assert called == ["lifespan"] * 3

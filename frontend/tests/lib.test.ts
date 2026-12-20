import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, createClient, fieldProblems, friendlyMessage } from "../src/lib/api-core.ts";
import { formatRupees, levelLabel, minutesLabel, plural } from "../src/lib/format.ts";
import { matchRoute, safeNext } from "../src/lib/route-match.ts";
import { validateDisplayName, validateEmail, validateNewPassword } from "../src/lib/validation.ts";

// ---- routes ----
test("matches static and parameter routes", () => {
  assert.deepEqual(matchRoute("/", "/"), {});
  assert.deepEqual(matchRoute("/courses/:slug", "/courses/python-basics"), { slug: "python-basics" });
  assert.deepEqual(matchRoute("/courses/:slug", "/courses/python-basics/"), { slug: "python-basics" });
  assert.equal(matchRoute("/courses/:slug", "/courses"), null);
  assert.equal(matchRoute("/courses/:slug", "/courses/a/b"), null);
  assert.equal(matchRoute("/login", "/register"), null);
});
test("decodes parameters and rejects malformed encodings", () => {
  assert.deepEqual(matchRoute("/x/:a", "/x/a%20b"), { a: "a b" });
  assert.equal(matchRoute("/x/:a", "/x/%E0%A4%A"), null);
});
test("next-page redirects stay on this site", () => {
  assert.equal(safeNext("/courses/x"), "/courses/x");
  for (const bad of ["https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)", "", null, undefined, "/a\nb"]) {
    assert.equal(safeNext(bad as string), "/dashboard", String(bad));
  }
  assert.equal(safeNext("nope", "/home"), "/home");
});

// ---- validation ----
test("email checks", () => {
  assert.equal(validateEmail("a@b.co"), null);
  for (const bad of ["", " ", "a", "a@b", "a b@c.d", "@b.c"]) assert.ok(validateEmail(bad), bad);
});
test("password and name checks", () => {
  assert.equal(validateNewPassword("12345678"), null);
  assert.ok(validateNewPassword("1234567"));
  assert.ok(validateNewPassword("x".repeat(129)));
  assert.equal(validateDisplayName(" Ali "), null);
  assert.ok(validateDisplayName("  "));
  assert.ok(validateDisplayName("x".repeat(101)));
});

// ---- formatting ----
test("formatting", () => {
  assert.equal(formatRupees(150000), "Rs 1,500");
  assert.equal(levelLabel("beginner"), "Beginner");
  assert.equal(levelLabel("other"), "other");
  assert.equal(plural(1, "lesson"), "1 lesson");
  assert.equal(plural(2, "lesson"), "2 lessons");
  assert.equal(minutesLabel(null), null);
  assert.equal(minutesLabel(45), "45 min");
  assert.equal(minutesLabel(90), "1 h 30 min");
  assert.equal(minutesLabel(120), "2 h");
});

// ---- API client ----
type Call = { url: string; init?: RequestInit };

function fakeFetch(handler: (call: Call, n: number) => Response | Promise<Response>) {
  const calls: Call[] = [];
  const fetcher = async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return handler({ url, init }, calls.length);
  };
  return { fetcher, calls };
}
const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });

test("sends cookies, never a token header, and JSON bodies", async () => {
  const { fetcher, calls } = fakeFetch(() => json({ ok: true }));
  const client = createClient({ base: "/api/v1", fetcher });
  await client.post("/x", { a: 1 });
  const init = calls[0]!.init!;
  assert.equal(calls[0]!.url, "/api/v1/x");
  assert.equal(init.credentials, "include");
  assert.equal(init.body, '{"a":1}');
  assert.ok(!Object.keys(init.headers as object).some((h) => h.toLowerCase() === "authorization"));
});

test("turns the standard error body into an ApiError", async () => {
  const { fetcher } = fakeFetch(() => json({ error: { code: "validation_error", message: "Some fields are invalid", details: [{ field: "email", message: "bad" }] } }, 422));
  const client = createClient({ base: "", fetcher });
  await assert.rejects(client.get("/x"), (e: unknown) => {
    assert.ok(e instanceof ApiError);
    assert.equal(e.status, 422);
    assert.deepEqual(fieldProblems(e), { email: "bad" });
    return true;
  });
});

test("non-JSON errors and network failures give safe messages", async () => {
  const html = createClient({ base: "", fetcher: fakeFetch(() => new Response("<html>", { status: 502 })).fetcher });
  await assert.rejects(html.get("/x"), (e: unknown) => e instanceof ApiError && e.status === 502 && !e.message.includes("<"));
  const down = createClient({ base: "", fetcher: async () => { throw new TypeError("fetch failed"); } });
  await assert.rejects(down.get("/x"), (e: unknown) => e instanceof ApiError && e.code === "network");
});

test("an expired session is renewed once and the request is retried", async () => {
  const { fetcher, calls } = fakeFetch((call, n) => {
    if (call.url.endsWith("/auth/refresh")) return json({ message: "ok" });
    return n === 1 ? json({ error: { code: "unauthorized", message: "no" } }, 401) : json({ value: 7 });
  });
  const client = createClient({ base: "", fetcher });
  assert.deepEqual(await client.get("/me"), { value: 7 });
  assert.deepEqual(calls.map((c) => c.url), ["/me", "/auth/refresh", "/me"]);
});

test("several requests failing together trigger one refresh", async () => {
  let refreshes = 0;
  const seen = new Set<string>();
  const { fetcher } = fakeFetch(async (call) => {
    if (call.url.endsWith("/auth/refresh")) {
      refreshes++;
      await new Promise((r) => setTimeout(r, 20));
      return json({ message: "ok" });
    }
    if (!seen.has(call.url)) {
      seen.add(call.url);
      return json({ error: { code: "unauthorized", message: "no" } }, 401);
    }
    return json({ url: call.url });
  });
  const client = createClient({ base: "", fetcher });
  await Promise.all([client.get("/a"), client.get("/b"), client.get("/c")]);
  assert.equal(refreshes, 1);
});

test("a session that cannot be renewed reports itself lost and fails", async () => {
  let lost = 0;
  const { fetcher } = fakeFetch(() => json({ error: { code: "unauthorized", message: "no" } }, 401));
  const client = createClient({ base: "", fetcher, onSessionLost: () => lost++ });
  await assert.rejects(client.get("/me"), (e: unknown) => e instanceof ApiError && e.status === 401);
  assert.equal(lost, 1);
});

test("auth endpoints never trigger a refresh loop", async () => {
  const { fetcher, calls } = fakeFetch(() => json({ error: { code: "unauthorized", message: "Email or password is incorrect" } }, 401));
  const client = createClient({ base: "", fetcher });
  await assert.rejects(client.post("/auth/login", {}), (e: unknown) => e instanceof ApiError && e.message === "Email or password is incorrect");
  assert.equal(calls.length, 1);
});

test("204 responses have no body", async () => {
  const client = createClient({ base: "", fetcher: fakeFetch(() => new Response(null, { status: 204 })).fetcher });
  assert.equal(await client.post("/x"), undefined);
});

test("friendly messages", () => {
  assert.match(friendlyMessage(new ApiError(429, "rate_limited", "x", [], 600)), /10 minutes/);
  assert.match(friendlyMessage(new ApiError(429, "rate_limited", "x", [], 30)), /1 minute\./);
  assert.match(friendlyMessage(new ApiError(403, "csrf_blocked", "x")), /Reload/);
  assert.equal(friendlyMessage(new ApiError(401, "unauthorized", "Email or password is incorrect")), "Email or password is incorrect");
  assert.equal(friendlyMessage(new Error("boom")), "Something went wrong. Try again.");
});

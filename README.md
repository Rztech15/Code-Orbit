# CodeOrbit

**Learn. Code. Build. Master.** A programming education platform (Python, C++, Web Development).

## Status
- Phase 1 (planning docs, repo skeleton): done.
- Phase 2 (UI design): design canvas only, not yet built as React code.
- Phase 3 (auth and database): code written; see "Verification status" below.
- Phase 4 (learning system API): code written; see "Verification status" below.
- Phase 5 (quizzes and grading): code written; see "Verification status" below.
- Phase 6 (coding lab backend): submissions, job queue, worker, grading and the signed runner contract are written. **No sandbox exists yet, so no code can run.** See `docs/adr/003-code-execution-sandbox.md`. The Monaco editor and browser preview are frontend work.
- Phase 7 (learning assistant): retrieval over verified FAQ, articles and lessons with fixed reply templates. Not generative AI. Code written; see "Verification status".
- Phase 8 (admin API): curriculum editing, publish rules, versions, knowledge base, users and roles, audit log, real overview counts. Code written; see "Verification status". It also covers quiz, question, exercise and test-case authoring. The admin screens are frontend work.
- Phase 9 (projects and certificates): project catalogue, link submissions, admin review, course certificates with public verification and revocation. Code written; see "Verification status". Achievements are not built.
- Phase 10 (plans and payments): manual Easypaisa payments. A student sends money, submits the transaction ID, and an admin checks it in the Easypaisa account before approving. There is no payment gateway and nothing is approved automatically. Account details come from `.env`. Code written; see "Verification status".
- Phase 11 (security): rate limits, CSRF origin check, security headers, request size limit, trusted-proxy client IP, a guard test that no route is added without sign-in, a sandbox acceptance suite (never run, no sandbox exists), CI with PostgreSQL, ruff config. See `docs/06-SECURITY.md` for what is and is not covered.
- Frontend, steps 1 to 8 (`frontend/`): React 19 + TypeScript app with landing, sign up, email verification, log in, password reset, course catalogue, course page with enrollment, and the learning dashboard. The lesson viewer (safe Markdown, examples, resources, mark complete, bookmark, previous/next, scroll position) is built. The quiz screens (start, timer, answering, server-graded result and review, past attempt) are built, and the course page now lists published quizzes. The Premium page (plans, Easypaisa instructions read from the server settings, transaction ID submission, payment history and status) is built. The first admin screens (overview counts and payment review: approve, or reject with a reason) are built; a course and lesson editor is built too (create courses, add modules, chapters and lessons, write lessons in Markdown with a preview, publish or unpublish each level; instructors see only their assigned courses). Students can also browse projects and submit a public https link, see reviewer feedback, claim a certificate from the course page, list their certificates, and anyone can verify a code at `/verify`. An admin Plans screen (create plans, change prices, show or hide) is built too. Quiz and exercise authoring, project authoring and review, certificate admin and admin users screens are not. The coding lab, projects, billing and admin screens are not built yet. It uses plain CSS tokens and a small built-in router instead of Tailwind, shadcn/ui and React Router. Vite and the dev proxy have not been run; see "Frontend verification" below.

## Structure
- `frontend/`: React + TypeScript + Vite app (scaffold arrives with the Phase 2 build)
- `backend/`: FastAPI service, Alembic, tests
- `runner/`: isolated code execution service (Release 2)
- `docs/`: PRD, architecture, database design, API spec, standards

## Backend setup
```
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then set SECRET_KEY and DATABASE_URL
alembic revision --autogenerate -m "initial schema"   # first time only; review the file, then commit it
alembic upgrade head
python -m scripts.seed_roles    # creates roles; set SUPERADMIN_EMAIL and SUPERADMIN_PASSWORD to also create the first admin
uvicorn app.main:app --reload
```

## Tests
```
pytest                                             # logic tests run; database tests skip
TEST_DATABASE_URL=postgresql+psycopg://... pytest  # full API tests, needs an empty PostgreSQL database
```

## Verification status (Phases 3 to 11)
- Verified: all code compiles. 256 unit tests pass: password hashing, tokens, production-config guards (16); learning rules such as resume, progress percent, streak, premium access and search escaping (20); grading, scoring, pass mark, timing, attempt limits and question validation (37); code-execution rules, output comparison, verdicts, hidden-test masking, rate limits and request signing (30); runner contract (2); assistant rules such as query building, reply templates, hints and daily quota (22); admin rules for slugs, publish readiness, reordering, audit diffs and role changes, quiz and exercise publish rules, grading lock and test-case checks (35); project link safety, review flow, certificate eligibility and verification codes (32); manual payment rules, transaction ids, plans and subscription periods (26); HTTP protections, client IP, CSRF, headers and body limit (27); rate-limit rules (6); the route sign-in guard (4). The 20 database-backed modules skip without PostgreSQL.
- Not yet run: the SQLAlchemy models, the initial migration, the auth, learning, quiz, coding, assistant, admin, project, certificate and payment endpoints, the worker, and about 175 database-backed API tests (the coding-lab ones use a fake runner).
- The "not yet run" items need FastAPI, SQLAlchemy and PostgreSQL, which were not available when this was written. Run the setup and tests above before relying on them.
- The assistant is retrieval over verified content (full-text search with fixed reply templates). It is not generative AI, and it says so when it has no answer.
- Never run: any real code in a sandbox. That needs the decision in ADR-003.
- Learning endpoints load progress per course in a loop. That is fine for a handful of enrollments and should be batched if dashboards get slow.
- The initial migration is not committed yet. Generate it with the autogenerate command above, review it, and commit it.

## Deployment (Phase 12)

`docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `frontend/vercel.json`, `ops/backup.sh`, `ops/restore.sh` and `docs/07-DEPLOYMENT.md` are written, and `docs/08-FIRST-RUN-CHECKLIST.md` lists the first-run steps in order. The compose file validates and the CI file parses; no image has been built and nothing has been started, because the writing machine has no Docker daemon. The first database migration does not exist yet: CI generates it on the first push (see the guide).

## Frontend verification

- `npm test` runs 39 tests of the API client, the Markdown parser, quiz and billing logic, route matching, validation and formatting. They passed.
- The source type-checks with `tsc` against a reduced React type shim (the real `@types/react` could not be installed offline). Run `npm run build` once with real dependencies to confirm.
- The pages were bundled with esbuild and opened in Chromium with a mocked API: landing (dark, light and phone width), log in, catalogue, course page and dashboard rendered with no console errors and no sideways scrolling.
- Not verified: Vite itself, the real backend, the verification email flow end to end, keyboard and screen-reader behaviour.

import { useState, type FormEvent } from "react";

import { Alert, Async, Button, ButtonLink, Empty, ErrorBox, Field, Loading } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { ApiError, friendlyMessage } from "../lib/api-core.ts";
import { cleanCode } from "../lib/project-logic.ts";
import { Link, useNavigate, useTitle } from "../lib/router.tsx";
import type { Certificate, Eligibility, VerifyResult } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

const day = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

export function MyCertificates() {
  useTitle("My certificates");
  const [list, reload] = useAsync(() => api.get<Certificate[]>("/me/certificates"), []);
  return (
    <div className="stack-lg">
      <h1>My certificates</h1>
      <Async state={list} retry={reload}>
        {(items) =>
          items.length === 0 ? (
            <Empty title="No certificates yet">
              <p className="muted">Finish every lesson and pass every quiz in a course, then claim it from the course page.</p>
              <ButtonLink to="/dashboard" variant="primary">My learning</ButtonLink>
            </Empty>
          ) : (
            items.map((c) => (
              <div className="card stack" key={c.id}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h3>{c.course_title}</h3>
                  {c.revoked && <span className="pill">Revoked</span>}
                </div>
                <span className="muted">Issued {day(c.issued_at)} to {c.holder_name}</span>
                <span>Code: <span className="mono">{c.code}</span></span>
                <div><Link to={`/verify/${c.code}`}>Public verification page</Link></div>
              </div>
            ))
          )
        }
      </Async>
    </div>
  );
}

/** Shown on the course page for enrolled students. */
export function CertificatePanel({ courseId }: { courseId: string }) {
  const [elig, reload] = useAsync(() => api.get<Eligibility>(`/courses/${courseId}/certificate/eligibility`), [courseId]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const claim = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/courses/${courseId}/certificate`);
      reload();
    } catch (e) {
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (elig.status === "loading") return null;
  if (elig.status === "error") return null; // The panel is optional. The rest of the page still works.
  const e = elig.data;
  return (
    <section className="card stack" aria-labelledby="cert">
      <h2 id="cert">Certificate</h2>
      {e.certificate_code ? (
        <p>
          You earned this certificate. <Link to="/certificates">See it</Link>
        </p>
      ) : (
        <>
          <p className="muted">
            Lessons {e.completed_lessons}/{e.total_lessons}
            {e.quizzes_total > 0 && <> · Quizzes passed {e.quizzes_passed}/{e.quizzes_total}</>}
          </p>
          {!e.eligible && e.reasons.length > 0 && <ul className="plain-list">{e.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
          {error && <Alert kind="error">{error}</Alert>}
          <div><Button variant="primary" disabled={!e.eligible || busy} onClick={claim}>{busy ? "Issuing…" : "Get my certificate"}</Button></div>
        </>
      )}
    </section>
  );
}

/** Public. Anyone with a code can check it. It shows a name and a course, nothing else. */
export function VerifyPage({ code }: { code?: string }) {
  useTitle("Verify a certificate");
  const navigate = useNavigate();
  const [text, setText] = useState(code ?? "");
  const [result, reloadResult] = useAsync<VerifyResult | null>(
    () => (code ? api.get<VerifyResult>(`/certificates/verify/${encodeURIComponent(cleanCode(code))}`) : Promise.resolve(null)),
    [code],
  );

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const c = cleanCode(text);
    if (c) navigate(`/verify/${encodeURIComponent(c)}`);
  };

  return (
    <div className="auth stack-lg">
      <h1>Verify a certificate</h1>
      <form className="card form" onSubmit={submit}>
        <Field label="Certificate code" placeholder="CO-XXXX-XXXX-XXXX-XXXX" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" />
        <div><Button type="submit" variant="primary">Check code</Button></div>
      </form>
      {code && result.status === "loading" && <Loading rows={1} />}
      {code && result.status === "error" &&
        (result.error instanceof ApiError && result.error.status === 404 ? (
          <Alert kind="error">No certificate has this code. Check each character and try again.</Alert>
        ) : (
          <ErrorBox error={result.error} onRetry={reloadResult} />
        ))}
      {code && result.status === "ready" && result.data && (
        <div className="card stack">
          {result.data.valid ? <Alert kind="ok">This certificate is valid.</Alert> : <Alert kind="error">This certificate was revoked{result.data.revoked_at ? ` on ${day(result.data.revoked_at)}` : ""}.</Alert>}
          <dl className="facts">
            <div><dt>Awarded to</dt><dd>{result.data.holder_name}</dd></div>
            <div><dt>Course</dt><dd>{result.data.course_title}</dd></div>
            <div><dt>Issued</dt><dd>{day(result.data.issued_at)}</dd></div>
          </dl>
        </div>
      )}
    </div>
  );
}

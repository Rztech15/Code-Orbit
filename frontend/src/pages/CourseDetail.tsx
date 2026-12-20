import { useState } from "react";

import { Alert, Async, Button, ButtonLink, Progress } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { friendlyMessage } from "../lib/api-core.ts";
import { useAuth } from "../lib/auth.tsx";
import { levelLabel, minutesLabel, plural } from "../lib/format.ts";
import { Link, useNavigate, useTitle } from "../lib/router.tsx";
import type { CourseDetail as Detail, Enrollment } from "../lib/types.ts";
import { CertificatePanel } from "./Certificates.tsx";
import { useAsync } from "../lib/useAsync.ts";

export function CourseDetail({ slug }: { slug: string }) {
  const { status } = useAuth();
  const navigate = useNavigate();
  const [course, reload] = useAsync(() => api.get<Detail>(`/courses/${encodeURIComponent(slug)}`), [slug]);
  const [mine, reloadMine] = useAsync(() => (status === "authed" ? api.get<Enrollment[]>("/me/enrollments") : Promise.resolve([])), [status]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useTitle(course.status === "ready" ? course.data.title : "Course");

  const enroll = async (id: string) => {
    if (status !== "authed") {
      navigate(`/login?next=${encodeURIComponent(`/courses/${slug}`)}`);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.post(`/courses/${id}/enroll`);
      reloadMine();
    } catch (e) {
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Async state={course} retry={reload}>
      {(c) => {
        const enrollment = mine.status === "ready" ? mine.data.find((e) => e.course_id === c.id) : undefined;
        const lessons = c.modules.reduce((n, m) => n + m.chapters.reduce((k, ch) => k + ch.lessons.length, 0), 0);
        return (
          <div className="stack-lg">
            <div className="stack">
              <div className="row">
                <span className="pill">{levelLabel(c.level)}</span>
                {c.is_free ? <span className="pill pill-free">Free</span> : <span className="pill">Premium</span>}
                <span className="muted">{plural(lessons, "lesson")}</span>
              </div>
              <h1>{c.title}</h1>
              {c.description && <p className="lede">{c.description}</p>}
              {error && <Alert kind="error">{error}</Alert>}
              <div className="row">
                {enrollment ? (
                  <>
                    <ButtonLink to={enrollment.resume_lesson_id ? `/lessons/${enrollment.resume_lesson_id}` : "/dashboard"} variant="primary">
                      {enrollment.completed_lessons > 0 ? "Continue course" : "Start course"}
                    </ButtonLink>
                    <div style={{ minWidth: 160, flex: "0 1 220px" }}>
                      <Progress percent={enrollment.percent} label="Course progress" />
                      <span className="muted">{enrollment.percent}% complete</span>
                    </div>
                  </>
                ) : (
                  <Button variant="primary" onClick={() => enroll(c.id)} disabled={busy || (status === "authed" && mine.status === "loading")}>
                    {busy ? "Enrolling…" : status === "authed" ? "Enroll" : "Log in to enroll"}
                  </Button>
                )}
              </div>
              {!c.is_free && !enrollment && <p className="muted">Premium courses need an active subscription to open lessons. <Link to="/premium">See Premium</Link>.</p>}
            </div>
            <section className="stack" aria-labelledby="outline">
              <h2 id="outline">What you will learn</h2>
              {c.modules.length === 0 ? (
                <p className="muted">Lessons are not published yet.</p>
              ) : (
                <div className="outline stack">
                  {c.modules.map((m, i) => (
                    <details key={m.id} open={i === 0}>
                      <summary>{m.title}</summary>
                      {m.description && <p className="muted" style={{ padding: "0 18px" }}>{m.description}</p>}
                      {m.chapters.map((ch) => (
                        <div key={ch.id}>
                          <h3 style={{ padding: "8px 18px 4px", fontSize: "1rem" }}>{ch.title}</h3>
                          <ul>
                            {ch.lessons.map((l) => (
                              <li key={l.id}>
                                <span>{l.title}</span>
                                <span>{minutesLabel(l.estimated_minutes)}</span>
                              </li>
                            ))}
                          </ul>
                        </div>
                      ))}
                    </details>
                  ))}
                </div>
              )}
            </section>
            {enrollment && <CertificatePanel courseId={c.id} />}
            {c.quizzes.length > 0 && (
              <section className="stack" aria-labelledby="quizzes">
                <h2 id="quizzes">Quizzes</h2>
                <ul className="plain-list">
                  {c.quizzes.map((q) => (
                    <li key={q.id}>{enrollment ? <Link to={`/quizzes/${q.id}`}>{q.title}</Link> : q.title}</li>
                  ))}
                </ul>
                {!enrollment && <p className="muted">Enroll to take the quizzes.</p>}
              </section>
            )}
          </div>
        );
      }}
    </Async>
  );
}

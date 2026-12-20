import { useEffect, useState } from "react";

import { CodeBlock, Markdown } from "../components/Markdown.tsx";
import { Alert, Async, Button, ButtonLink } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { ApiError, friendlyMessage } from "../lib/api-core.ts";
import { minutesLabel } from "../lib/format.ts";
import { safeHref } from "../lib/markdown.ts";
import { Link, useTitle } from "../lib/router.tsx";
import type { Lesson as LessonData, Progress } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

export function LessonPage({ id }: { id: string }) {
  const [lesson, reload] = useAsync(() => api.get<LessonData>(`/lessons/${encodeURIComponent(id)}`), [id]);
  useTitle(lesson.status === "ready" ? lesson.data.title : "Lesson");

  if (lesson.status === "error" && lesson.error instanceof ApiError) {
    const e = lesson.error;
    if (e.code === "premium_required" || e.code === "not_enrolled" || e.status === 403) {
      return (
        <div className="auth stack-lg">
          <h1>{e.code === "premium_required" ? "Premium course" : "Enroll to open this lesson"}</h1>
          <Alert kind="error">{e.code === "not_enrolled" ? "Enroll in the course first, then open the lesson." : e.message}</Alert>
          <div><ButtonLink to="/courses">Back to courses</ButtonLink></div>
        </div>
      );
    }
  }

  return (
    <Async state={lesson} retry={reload}>
      {(l) => <LessonBody key={l.id} lesson={l} />}
    </Async>
  );
}

function LessonBody({ lesson }: { lesson: LessonData }) {
  const [completed, setCompleted] = useState(lesson.completed);
  const [bookmarked, setBookmarked] = useState(lesson.bookmarked);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [percent, setPercent] = useState<number | null>(null);

  // Remember how far down the lesson the person got, so the dashboard can resume here.
  useEffect(() => {
    let last = 0;
    const timer = setInterval(() => {
      const y = Math.round(window.scrollY);
      if (Math.abs(y - last) > 200) {
        last = y;
        void api.put(`/lessons/${lesson.id}/position`, { position: y }).catch(() => undefined);
      }
    }, 5000);
    return () => clearInterval(timer);
  }, [lesson.id]);

  const complete = async () => {
    setBusy(true);
    setError(null);
    try {
      const p = await api.post<Progress>(`/lessons/${lesson.id}/complete`);
      setCompleted(true);
      setPercent(p.percent);
    } catch (e) {
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const toggleBookmark = async () => {
    setError(null);
    const next = !bookmarked;
    setBookmarked(next);
    try {
      if (next) await api.put(`/lessons/${lesson.id}/bookmark`);
      else await api.del(`/lessons/${lesson.id}/bookmark`);
    } catch (e) {
      setBookmarked(!next);
      setError(friendlyMessage(e));
    }
  };

  return (
    <article className="lesson stack-lg">
      <header className="stack">
        <h1>{lesson.title}</h1>
        <div className="row">
          {minutesLabel(lesson.estimated_minutes) && <span className="muted">{minutesLabel(lesson.estimated_minutes)}</span>}
          {completed && <span className="pill pill-free">Completed</span>}
          <Button small onClick={toggleBookmark} aria-pressed={bookmarked}>
            {bookmarked ? "Bookmarked" : "Bookmark"}
          </Button>
        </div>
      </header>
      <Markdown source={lesson.content_md} />
      {lesson.examples.length > 0 && (
        <section className="stack" aria-labelledby="examples">
          <h2 id="examples">Examples</h2>
          {lesson.examples.map((ex) => (
            <div className="stack" key={ex.id}>
              <h3>{ex.title}</h3>
              <CodeBlock lang={ex.language} code={ex.code} />
              {ex.explanation && <p className="muted">{ex.explanation}</p>}
            </div>
          ))}
        </section>
      )}
      {lesson.resources.length > 0 && (
        <section className="stack" aria-labelledby="resources">
          <h2 id="resources">Further reading</h2>
          <ul className="plain-list">
            {lesson.resources.map((r) => {
              const href = safeHref(r.url);
              return <li key={r.id}>{href ? <a href={href} target="_blank" rel="noopener noreferrer">{r.title}</a> : r.title}</li>;
            })}
          </ul>
        </section>
      )}
      {error && <Alert kind="error">{error}</Alert>}
      {percent !== null && <Alert kind="ok">Saved. You are {percent}% through this course.</Alert>}
      <nav className="lesson-nav" aria-label="Lesson navigation">
        {lesson.previous_lesson_id ? <ButtonLink to={`/lessons/${lesson.previous_lesson_id}`}>Previous lesson</ButtonLink> : <span />}
        {!completed && (
          <Button variant="primary" onClick={complete} disabled={busy}>
            {busy ? "Saving…" : "Mark as complete"}
          </Button>
        )}
        {lesson.next_lesson_id ? (
          <ButtonLink to={`/lessons/${lesson.next_lesson_id}`} variant={completed ? "primary" : "secondary"}>Next lesson</ButtonLink>
        ) : (
          completed && <Link to="/dashboard">Back to my learning</Link>
        )}
      </nav>
    </article>
  );
}

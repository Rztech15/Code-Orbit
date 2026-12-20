import { useEffect, useRef, useState } from "react";

import { Alert, Async, Button, ButtonLink, Loading } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { friendlyMessage } from "../lib/api-core.ts";
import { minutesLabel } from "../lib/format.ts";
import {
  attemptsLabel,
  buildAnswers,
  clock,
  isAnswered,
  pick,
  secondsLeft,
  unansweredCount,
  type Draft,
} from "../lib/quiz-logic.ts";
import { Link, useTitle } from "../lib/router.tsx";
import type { AttemptStart, QuizInfo, QuizQuestion, QuizResult } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

type Phase = { kind: "intro" } | { kind: "taking"; attempt: AttemptStart } | { kind: "result"; result: QuizResult };

export function QuizPage({ id }: { id: string }) {
  const [info, reloadInfo] = useAsync(() => api.get<QuizInfo>(`/quizzes/${encodeURIComponent(id)}`), [id]);
  const [phase, setPhase] = useState<Phase>({ kind: "intro" });
  useTitle(info.status === "ready" ? info.data.title : "Quiz");

  return (
    <div className="lesson stack-lg">
      <Async state={info} retry={reloadInfo}>
        {(q) => (
          <>
            <h1>{q.title}</h1>
            {phase.kind === "intro" && (
              <Intro info={q} onStart={(attempt) => setPhase({ kind: "taking", attempt })} />
            )}
            {phase.kind === "taking" && (
              <Taking
                attempt={phase.attempt}
                onDone={(result) => {
                  setPhase({ kind: "result", result });
                  reloadInfo();
                  window.scrollTo(0, 0);
                }}
              />
            )}
            {phase.kind === "result" && (
              <Result result={phase.result} canRetry={phase.result.attempts_left !== 0} onRetry={() => setPhase({ kind: "intro" })} />
            )}
          </>
        )}
      </Async>
    </div>
  );
}

function Intro({ info, onStart }: { info: QuizInfo; onStart: (a: AttemptStart) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const none = info.attempts_left === 0;

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      onStart(await api.post<AttemptStart>(`/quizzes/${info.id}/attempts`));
    } catch (e) {
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card stack">
      <ul className="plain-list">
        <li>{info.question_count} questions</li>
        <li>Pass mark: {info.pass_percent}%</li>
        <li>{info.time_limit_seconds ? `Time limit: ${minutesLabel(Math.ceil(info.time_limit_seconds / 60))}` : "No time limit"}</li>
        <li>{attemptsLabel(info.attempts_left)}</li>
        {info.best_percent !== null && <li>Your best score: {info.best_percent}%</li>}
      </ul>
      {info.time_limit_seconds && <p className="muted">The timer starts when you press Start. Answers are graded by the server when you submit.</p>}
      {error && <Alert kind="error">{error}</Alert>}
      <div>
        <Button variant="primary" onClick={start} disabled={busy || none}>
          {none ? "No attempts left" : busy ? "Starting…" : info.attempts_used > 0 ? "Start another attempt" : "Start quiz"}
        </Button>
      </div>
    </div>
  );
}

function Taking({ attempt, onDone }: { attempt: AttemptStart; onDone: (r: QuizResult) => void }) {
  const [draft, setDraft] = useState<Draft>({});
  const [left, setLeft] = useState<number | null>(() => secondsLeft(attempt.deadline, Date.now()));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sent = useRef(false);
  const latest = useRef(draft);
  latest.current = draft;

  const submit = async () => {
    if (sent.current) return;
    sent.current = true;
    setBusy(true);
    setError(null);
    try {
      const result = await api.post<QuizResult>(`/attempts/${attempt.attempt_id}/submit`, {
        answers: buildAnswers(attempt.questions, latest.current),
      });
      onDone(result);
    } catch (e) {
      sent.current = false;
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  // The server decides the real deadline. This only shows the clock and submits when it reaches zero.
  useEffect(() => {
    if (!attempt.deadline) return;
    const timer = setInterval(() => {
      const s = secondsLeft(attempt.deadline, Date.now());
      setLeft(s);
      if (s === 0) {
        clearInterval(timer);
        void submit();
      }
    }, 1000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt.deadline]);

  const missing = unansweredCount(attempt.questions, draft);

  return (
    <form
      className="stack-lg"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      {left !== null && (
        <div className={`timer${left <= 60 ? " timer-low" : ""}`} role="timer" aria-label="Time left">
          {clock(left)}
        </div>
      )}
      {attempt.questions.map((q, i) => (
        <Question key={q.id} q={q} index={i} draft={draft} setDraft={setDraft} />
      ))}
      {error && <Alert kind="error">{error}</Alert>}
      <div className="stack">
        {missing > 0 && <p className="muted">{missing === 1 ? "1 question is" : `${missing} questions are`} unanswered.</p>}
        <div>
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "Submitting…" : "Submit answers"}
          </Button>
        </div>
      </div>
    </form>
  );
}

function Question({ q, index, draft, setDraft }: { q: QuizQuestion; index: number; draft: Draft; setDraft: (d: Draft) => void }) {
  const chosen = Array.isArray(draft[q.id]) ? (draft[q.id] as string[]) : [];
  const labelId = `q-${q.id}`;
  return (
    <div className="card question" role="group" aria-labelledby={labelId}>
      <div className="question-head" id={labelId}>
        <span className="muted">Question {index + 1}</span>
        <span className="question-prompt">{q.prompt}</span>
      </div>
      {q.type === "fill_blank" ? (
        <input
          className="input"
          aria-label="Your answer"
          autoComplete="off"
          value={typeof draft[q.id] === "string" ? (draft[q.id] as string) : ""}
          onChange={(e) => setDraft({ ...draft, [q.id]: e.target.value })}
          maxLength={500}
        />
      ) : (
        <div className="stack" style={{ gap: 8 }}>
          {q.type === "multiple" && <span className="muted">Select all that apply.</span>}
          {q.options.map((o) => (
            <label key={o.id} className={`choice${chosen.includes(o.id) ? " choice-on" : ""}`}>
              <input
                type={q.type === "multiple" ? "checkbox" : "radio"}
                name={q.id}
                checked={chosen.includes(o.id)}
                onChange={() => setDraft(pick(draft, q, o.id))}
              />
              <span>{o.text}</span>
            </label>
          ))}
        </div>
      )}
      {!isAnswered(q, draft) && <span className="sr-only">Not answered yet</span>}
    </div>
  );
}

function Result({ result, canRetry, onRetry }: { result: QuizResult; canRetry: boolean; onRetry: () => void }) {
  return (
    <div className="stack-lg">
      <div className={`card result ${result.passed ? "result-pass" : "result-fail"}`}>
        <strong>{result.percent}%</strong>
        <div className="stack" style={{ gap: 4 }}>
          <h2>{result.passed ? "You passed" : "Not passed yet"}</h2>
          <span className="muted">
            {result.score} of {result.max_score} points. Pass mark {result.pass_percent}%.
          </span>
          {result.expired && <span className="muted">Time ran out, so only answers received before the deadline were graded.</span>}
        </div>
      </div>
      <section className="stack" aria-labelledby="review">
        <h2 id="review">Review</h2>
        {result.questions.map((q, i) => (
          <div className="card stack" key={q.question_id}>
            <div className="row">
              <span className={`pill ${q.correct ? "pill-free" : ""}`}>{q.correct ? "Correct" : "Incorrect"}</span>
              <span className="muted">Question {i + 1} · {q.points_earned}/{q.points}</span>
            </div>
            <p>{q.prompt}</p>
            {q.accepted_answers && !q.correct && <p className="muted">Accepted: {q.accepted_answers.join(", ")}</p>}
            {q.explanation && <p className="muted">{q.explanation}</p>}
          </div>
        ))}
      </section>
      <div className="row">
        {canRetry && <Button variant="primary" onClick={onRetry}>Try again</Button>}
        <ButtonLink to="/dashboard">Back to my learning</ButtonLink>
        <Link to="/courses">Courses</Link>
      </div>
    </div>
  );
}

/** A past attempt's result, opened from history. */
export function AttemptPage({ id }: { id: string }) {
  const [result, reload] = useAsync(() => api.get<QuizResult>(`/attempts/${encodeURIComponent(id)}`), [id]);
  useTitle("Quiz result");
  if (result.status === "loading") return <Loading />;
  return (
    <div className="lesson stack-lg">
      <Async state={result} retry={reload}>
        {(r) => (
          <>
            <h1>{r.quiz_title}</h1>
            <Result result={r} canRetry={false} onRetry={() => undefined} />
          </>
        )}
      </Async>
    </div>
  );
}

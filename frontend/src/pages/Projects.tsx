import { useState, type FormEvent } from "react";

import { Markdown } from "../components/Markdown.tsx";
import { Alert, Async, Button, Empty, Field } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { friendlyMessage } from "../lib/api-core.ts";
import { categoryLabel, submissionLabel, validateProjectUrl } from "../lib/project-logic.ts";
import { levelLabel } from "../lib/format.ts";
import { Link, useTitle } from "../lib/router.tsx";
import type { ProjectDetail, ProjectSummary } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

const day = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

export function ProjectList() {
  useTitle("Projects");
  const [list, reload] = useAsync(() => api.get<ProjectSummary[]>("/projects"), []);
  return (
    <div className="stack-lg">
      <div className="stack">
        <h1>Projects</h1>
        <p className="lede">Build something real, share the link, and get feedback from a reviewer.</p>
      </div>
      <Async state={list} retry={reload}>
        {(items) =>
          items.length === 0 ? (
            <Empty title="No projects yet">
              <p className="muted">Projects will appear here when they are published.</p>
            </Empty>
          ) : (
            <div className="grid">
              {items.map((p) => (
                <Link key={p.id} to={`/projects/${p.slug}`} className="card card-link">
                  <div className="row">
                    <span className="pill">{categoryLabel(p.category)}</span>
                    <span className="pill">{levelLabel(p.difficulty)}</span>
                  </div>
                  <h3>{p.title}</h3>
                </Link>
              ))}
            </div>
          )
        }
      </Async>
    </div>
  );
}

export function ProjectPage({ slug }: { slug: string }) {
  const [project, reload] = useAsync(() => api.get<ProjectDetail>(`/projects/${encodeURIComponent(slug)}`), [slug]);
  useTitle(project.status === "ready" ? project.data.title : "Project");
  return (
    <Async state={project} retry={reload}>
      {(p) => (
        <div className="lesson stack-lg">
          <p><Link to="/projects">All projects</Link></p>
          <div className="stack">
            <div className="row">
              <span className="pill">{categoryLabel(p.category)}</span>
              <span className="pill">{levelLabel(p.difficulty)}</span>
            </div>
            <h1>{p.title}</h1>
          </div>
          <Markdown source={p.requirements_md} />
          {p.criteria.length > 0 && (
            <section className="stack" aria-labelledby="criteria">
              <h2 id="criteria">What reviewers look for</h2>
              <ul className="plain-list">{p.criteria.map((c) => <li key={c}>{c}</li>)}</ul>
            </section>
          )}
          <section className="stack" aria-labelledby="submit">
            <h2 id="submit">Submit your project</h2>
            {p.can_submit ? <SubmitForm id={p.id} onDone={reload} /> : <Alert kind="ok">{p.cannot_submit_reason ?? "You cannot submit right now."}</Alert>}
          </section>
          {p.my_submissions.length > 0 && (
            <section className="stack" aria-labelledby="mine">
              <h2 id="mine">Your submissions</h2>
              {p.my_submissions.map((s) => (
                <div className="card stack" key={s.id} style={{ gap: 8 }}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span className="muted">Sent {day(s.created_at)}</span>
                    <span className={`pill ${s.status === "approved" ? "pill-free" : ""}`}>{submissionLabel(s.status)}</span>
                  </div>
                  <a href={s.repo_or_file_url} target="_blank" rel="noopener noreferrer" style={{ overflowWrap: "anywhere" }}>{s.repo_or_file_url}</a>
                  {s.feedback && <p>{s.feedback}</p>}
                </div>
              ))}
            </section>
          )}
        </div>
      )}
    </Async>
  );
}

function SubmitForm({ id, onDone }: { id: string; onDone: () => void }) {
  const [url, setUrl] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const p = validateProjectUrl(url);
    setProblem(p);
    setError(null);
    if (p) return;
    setBusy(true);
    try {
      await api.post(`/projects/${id}/submissions`, { url: url.trim() });
      setUrl("");
      onDone();
    } catch (err) {
      setError(friendlyMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card form" onSubmit={submit} noValidate>
      {error && <Alert kind="error">{error}</Alert>}
      <Field label="Link to your project" type="url" inputMode="url" placeholder="https://github.com/you/project" value={url} onChange={(e) => setUrl(e.target.value)} error={problem} hint="A public GitHub repository or a live page. Make sure anyone with the link can open it." />
      <div><Button type="submit" variant="primary" disabled={busy}>{busy ? "Sending…" : "Send for review"}</Button></div>
    </form>
  );
}

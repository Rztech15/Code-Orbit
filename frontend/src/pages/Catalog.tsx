import { Async, Empty, Field } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { levelLabel, plural } from "../lib/format.ts";
import { Link, useSearchParams, useTitle } from "../lib/router.tsx";
import type { CoursePage, LearningPath } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";
import { useEffect, useState } from "react";

export function Catalog() {
  useTitle("Courses");
  const [params, setParams] = useSearchParams();
  const path = params.get("path") ?? "";
  const level = params.get("level") ?? "";
  const q = params.get("q") ?? "";
  const [text, setText] = useState(q);

  // Search as the person pauses typing, not on every key.
  useEffect(() => {
    if (text === q) return;
    const t = setTimeout(() => setParams({ q: text.trim() }), 350);
    return () => clearTimeout(t);
  }, [text, q, setParams]);

  const [paths] = useAsync(() => api.get<LearningPath[]>("/learning-paths"), []);
  const [courses, reload] = useAsync(() => {
    const query = new URLSearchParams({ page_size: "50" });
    if (path) query.set("path", path);
    if (level) query.set("level", level);
    if (q) query.set("q", q);
    return api.get<CoursePage>(`/courses?${query}`);
  }, [path, level, q]);

  const filtered = !!(path || level || q);

  return (
    <div className="stack-lg">
      <h1>Courses</h1>
      <div className="filters">
        <Field label="Search" type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Python, loops, HTML…" />
        <div className="field">
          <label htmlFor="f-path">Path</label>
          <select id="f-path" className="input" value={path} onChange={(e) => setParams({ path: e.target.value })}>
            <option value="">All paths</option>
            {paths.status === "ready" && paths.data.map((p) => <option key={p.id} value={p.slug}>{p.title}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="f-level">Level</label>
          <select id="f-level" className="input" value={level} onChange={(e) => setParams({ level: e.target.value })}>
            <option value="">Any level</option>
            <option value="beginner">Beginner</option>
            <option value="intermediate">Intermediate</option>
            <option value="advanced">Advanced</option>
          </select>
        </div>
      </div>
      <Async state={courses} retry={reload}>
        {(page) =>
          page.items.length === 0 ? (
            <Empty title={filtered ? "No courses match" : "No courses yet"}>
              <p className="muted">{filtered ? "Clear a filter or search for something else." : "Courses will appear here when they are published."}</p>
            </Empty>
          ) : (
            <>
              <p className="muted" aria-live="polite">{plural(page.total, "course")}</p>
              <div className="grid">
                {page.items.map((c) => (
                  <Link key={c.id} to={`/courses/${c.slug}`} className="card card-link">
                    <div className="row">
                      <span className="pill">{levelLabel(c.level)}</span>
                      {c.is_free ? <span className="pill pill-free">Free</span> : <span className="pill">Premium</span>}
                    </div>
                    <h3>{c.title}</h3>
                    {c.description && <p className="muted">{c.description}</p>}
                  </Link>
                ))}
              </div>
            </>
          )
        }
      </Async>
    </div>
  );
}

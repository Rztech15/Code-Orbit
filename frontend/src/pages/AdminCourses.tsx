import { useState, type FormEvent } from "react";

import { Markdown } from "../components/Markdown.tsx";
import { Alert, Async, Button, Empty, Field } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { fieldProblems, friendlyMessage } from "../lib/api-core.ts";
import { levelLabel } from "../lib/format.ts";
import { Link, useNavigate, useTitle } from "../lib/router.tsx";
import { slugify, validSlug } from "../lib/slug.ts";
import type { AdminCourse, AdminLesson, CourseTree } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

const statusPill = (status: string) => <span className={`pill ${status === "published" ? "pill-free" : ""}`}>{status === "published" ? "Published" : status === "archived" ? "Archived" : "Draft"}</span>;

/** Runs an action, reports its error in place, and refreshes afterwards. */
function useAction(after: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      after();
    } catch (e) {
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

export function AdminCourseList() {
  useTitle("Courses");
  const navigate = useNavigate();
  const [courses, reload] = useAsync(() => api.get<AdminCourse[]>("/admin/courses"), []);
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [slug, setSlug] = useState("");
  const [slugEdited, setSlugEdited] = useState(false);
  const [level, setLevel] = useState("beginner");
  const [isFree, setIsFree] = useState(true);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (!title.trim()) found.title = "Enter a title.";
    if (!validSlug(slug)) found.slug = "Use lower-case letters, numbers and single hyphens.";
    setProblems(found);
    setError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      const c = await api.post<AdminCourse>("/admin/courses", { title: title.trim(), slug, level, is_free: isFree });
      navigate(`/admin/courses/${c.id}`);
    } catch (err) {
      const f = fieldProblems(err);
      if (Object.keys(f).length) setProblems(f);
      else setError(friendlyMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack-lg">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h1>Courses</h1>
        {!creating && <Button variant="primary" onClick={() => setCreating(true)}>New course</Button>}
      </div>
      {creating && (
        <form className="card form" onSubmit={create} noValidate>
          <h2>New course</h2>
          {error && <Alert kind="error">{error}</Alert>}
          <Field
            label="Title"
            value={title}
            onChange={(e) => {
              setTitle(e.target.value);
              if (!slugEdited) setSlug(slugify(e.target.value));
            }}
            error={problems.title}
          />
          <Field
            label="Web address name"
            hint="Shown in the address: /courses/this-name"
            value={slug}
            onChange={(e) => {
              setSlug(e.target.value);
              setSlugEdited(true);
            }}
            error={problems.slug}
          />
          <div className="field">
            <label htmlFor="nc-level">Level</label>
            <select id="nc-level" className="input" value={level} onChange={(e) => setLevel(e.target.value)}>
              <option value="beginner">Beginner</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
            </select>
          </div>
          <label className="choice">
            <input type="checkbox" checked={isFree} onChange={(e) => setIsFree(e.target.checked)} />
            <span>Free course</span>
          </label>
          <div className="row">
            <Button type="submit" variant="primary" disabled={busy}>{busy ? "Creating…" : "Create course"}</Button>
            <Button type="button" variant="quiet" onClick={() => setCreating(false)}>Cancel</Button>
          </div>
        </form>
      )}
      <Async state={courses} retry={reload}>
        {(list) =>
          list.length === 0 ? (
            <Empty title="No courses yet">
              <p className="muted">Create the first one. It stays hidden from students until you publish it.</p>
            </Empty>
          ) : (
            <ul className="stack plain-list" style={{ listStyle: "none", padding: 0 }}>
              {list.map((c) => (
                <li className="card course-row" key={c.id}>
                  <div className="stack" style={{ gap: 6 }}>
                    <h3><Link to={`/admin/courses/${c.id}`}>{c.title}</Link></h3>
                    <span className="muted">{levelLabel(c.level)} · {c.is_free ? "Free" : "Premium"} · version {c.current_version}</span>
                  </div>
                  {statusPill(c.status)}
                </li>
              ))}
            </ul>
          )
        }
      </Async>
    </div>
  );
}

function AddRow({ label, placeholder, onAdd }: { label: string; placeholder: string; onAdd: (title: string) => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!open) return <div><Button small variant="quiet" onClick={() => setOpen(true)}>{label}</Button></div>;
  return (
    <form
      className="stack"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!title.trim()) return setError("Enter a title.");
        setBusy(true);
        setError(null);
        try {
          await onAdd(title.trim());
          setTitle("");
          setOpen(false);
        } catch (err) {
          setError(friendlyMessage(err));
        } finally {
          setBusy(false);
        }
      }}
    >
      <input className="input" aria-label={placeholder} placeholder={placeholder} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} autoFocus />
      {error && <span className="field-error" role="alert">{error}</span>}
      <div className="row">
        <Button small type="submit" variant="primary" disabled={busy}>Add</Button>
        <Button small type="button" variant="quiet" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  );
}

function PublishToggle({ kind, id, status, onDone }: { kind: "courses" | "modules" | "chapters" | "lessons"; id: string; status: string; onDone: () => void }) {
  const { busy, error, run } = useAction(onDone);
  const published = status === "published";
  return (
    <span className="row" style={{ gap: 8 }}>
      {statusPill(status)}
      <Button small disabled={busy} onClick={() => run(() => api.post(`/admin/${kind}/${id}/${published ? "unpublish" : "publish"}`))}>
        {published ? "Unpublish" : "Publish"}
      </Button>
      {error && <span className="field-error" role="alert">{error}</span>}
    </span>
  );
}

export function AdminCourse({ id }: { id: string }) {
  const [tree, reload] = useAsync(() => api.get<CourseTree>(`/admin/courses/${encodeURIComponent(id)}`), [id]);
  useTitle(tree.status === "ready" ? tree.data.course.title : "Course");

  return (
    <Async state={tree} retry={reload}>
      {({ course, modules }) => (
        <div className="stack-lg">
          <div className="stack">
            <p><Link to="/admin/courses">All courses</Link></p>
            <h1>{course.title}</h1>
            <div className="row">
              <PublishToggle kind="courses" id={course.id} status={course.status} onDone={reload} />
              <span className="muted">{levelLabel(course.level)} · {course.is_free ? "Free" : "Premium"} · /courses/{course.slug}</span>
            </div>
            <p className="muted">A course can be published only when it has published lessons. Students see published items only.</p>
          </div>
          <section className="stack" aria-labelledby="structure">
            <h2 id="structure">Structure</h2>
            {modules.length === 0 && <p className="muted">No modules yet. Start with one.</p>}
            {modules.map((m) => (
              <div className="card stack" key={m.id}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h3>{m.title}</h3>
                  <PublishToggle kind="modules" id={m.id} status={m.status} onDone={reload} />
                </div>
                {m.chapters.map((ch) => (
                  <div className="stack outline-chapter" key={ch.id}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <strong>{ch.title}</strong>
                      <PublishToggle kind="chapters" id={ch.id} status={ch.status} onDone={reload} />
                    </div>
                    <ul className="plain-list" style={{ listStyle: "none", padding: 0 }}>
                      {ch.lessons.map((l) => (
                        <li className="row" key={l.id} style={{ justifyContent: "space-between" }}>
                          <Link to={`/admin/lessons/${l.id}`}>{l.title}</Link>
                          <PublishToggle kind="lessons" id={l.id} status={l.status} onDone={reload} />
                        </li>
                      ))}
                    </ul>
                    <AddRow label="Add lesson" placeholder="Lesson title" onAdd={(title) => api.post(`/admin/chapters/${ch.id}/lessons`, { title }).then(reload)} />
                  </div>
                ))}
                <AddRow label="Add chapter" placeholder="Chapter title" onAdd={(title) => api.post(`/admin/modules/${m.id}/chapters`, { title }).then(reload)} />
              </div>
            ))}
            <AddRow label="Add module" placeholder="Module title" onAdd={(title) => api.post(`/admin/courses/${course.id}/modules`, { title }).then(reload)} />
          </section>
        </div>
      )}
    </Async>
  );
}

export function AdminLessonEditor({ id }: { id: string }) {
  const [lesson, reload] = useAsync(() => api.get<AdminLesson>(`/admin/lessons/${encodeURIComponent(id)}`), [id]);
  useTitle("Edit lesson");
  return (
    <Async state={lesson} retry={reload}>
      {(l) => <LessonForm key={`${l.id}-${l.status}`} lesson={l} reload={reload} />}
    </Async>
  );
}

function LessonForm({ lesson, reload }: { lesson: AdminLesson; reload: () => void }) {
  const [title, setTitle] = useState(lesson.title);
  const [minutes, setMinutes] = useState(lesson.estimated_minutes?.toString() ?? "");
  const [content, setContent] = useState(lesson.content_md);
  const [preview, setPreview] = useState(false);
  const [saved, setSaved] = useState(false);
  // `base` is the last saved copy, so "unsaved changes" is judged against what the server holds now.
  const [base, setBase] = useState(lesson);
  const { busy, error, run } = useAction(() => setSaved(true));
  const dirty = title !== base.title || content !== base.content_md || minutes !== (base.estimated_minutes?.toString() ?? "");

  const save = (e: FormEvent) => {
    e.preventDefault();
    setSaved(false);
    const n = minutes.trim() ? Number(minutes) : null;
    void run(async () => {
      const next = await api.patch<AdminLesson>(`/admin/lessons/${lesson.id}`, { title: title.trim(), content_md: content, estimated_minutes: n });
      setBase(next);
      setTitle(next.title);
    });
  };

  return (
    <form className="stack-lg" onSubmit={save} style={{ maxWidth: 900 }}>
      <h1>Edit lesson</h1>
      <div className="row">
        <PublishToggle kind="lessons" id={lesson.id} status={lesson.status} onDone={reload} />
        {dirty && <span className="muted">Save before you publish. Publishing uses the saved text.</span>}
      </div>
      <Field label="Title" value={title} onChange={(e) => setTitle(e.target.value)} />
      <Field label="Minutes to read (optional)" inputMode="numeric" value={minutes} onChange={(e) => setMinutes(e.target.value.replace(/[^0-9]/g, ""))} style={{ maxWidth: 200 }} />
      <div className="stack">
        <div className="row" role="group" aria-label="Editor mode">
          <Button small type="button" variant={preview ? "secondary" : "primary"} aria-pressed={!preview} onClick={() => setPreview(false)}>Write</Button>
          <Button small type="button" variant={preview ? "primary" : "secondary"} aria-pressed={preview} onClick={() => setPreview(true)}>Preview</Button>
        </div>
        {preview ? (
          <div className="card"><Markdown source={content || "Nothing written yet."} /></div>
        ) : (
          <div className="field">
            <label htmlFor="lesson-body">Lesson text (Markdown)</label>
            <textarea id="lesson-body" className="input editor" value={content} onChange={(e) => setContent(e.target.value)} rows={18} spellCheck />
            <span className="hint">Headings with ##, lists with -, code between three backticks, links as [text](https://…).</span>
          </div>
        )}
      </div>
      {error && <Alert kind="error">{error}</Alert>}
      {saved && !dirty && <Alert kind="ok">Saved.</Alert>}
      <div className="row">
        <Button type="submit" variant="primary" disabled={busy || !dirty}>{busy ? "Saving…" : "Save changes"}</Button>
        <Button type="button" variant="quiet" onClick={() => history.back()}>Back</Button>
      </div>
    </form>
  );
}

import { Async, ButtonLink, Empty } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { useAuth } from "../lib/auth.tsx";
import { levelLabel } from "../lib/format.ts";
import { Link, useTitle } from "../lib/router.tsx";
import type { CoursePage } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

const PATHS = [
  { name: "Python", text: "Start with variables, loops and functions, then move to files, data and small programs." },
  { name: "C++", text: "Learn how programs work close to the machine: types, memory, and structure that scales." },
  { name: "Web Development", text: "Build pages with HTML and CSS, then make them interactive with JavaScript." },
];

export function Landing() {
  useTitle("");
  const { status } = useAuth();
  const [courses, reload] = useAsync(() => api.get<CoursePage>("/courses?page_size=3"), []);

  return (
    <div className="stack-lg">
      <section className="hero">
        <div className="stack" style={{ gap: 24 }}>
          <p className="tagline">Learn. Code. Build. Master.</p>
          <h1>Programming, taught in small steps you can finish.</h1>
          <p className="lede">
            Structured lessons in Python, C++ and web development. Quizzes are graded on the server, your progress is saved, and a
            finished course earns a certificate anyone can verify.
          </p>
          <div className="row">
            {status === "authed" ? (
              <ButtonLink to="/dashboard" variant="primary">
                Continue learning
              </ButtonLink>
            ) : (
              <ButtonLink to="/register" variant="primary">
                Create a free account
              </ButtonLink>
            )}
            <ButtonLink to="/courses">Browse courses</ButtonLink>
          </div>
        </div>
        <div className="code-panel" aria-hidden="true">
          <header>
            <span className="mono">first_program.py</span>
            <span>Python</span>
          </header>
          <pre>
            <code>
              <span className="cm"># Your first lesson ends with something like this</span>
              {"\n"}
              <span className="kw">def</span> greet(name):{"\n"}
              {"    "}
              <span className="kw">return</span> f<span className="cm">"Hello, {"{name}"}!"</span>
              {"\n\n"}
              <span className="kw">for</span> student <span className="kw">in</span> [<span className="cm">"Ayesha"</span>,{" "}
              <span className="cm">"Bilal"</span>]:{"\n"}
              {"    "}print(greet(student))
            </code>
          </pre>
        </div>
      </section>

      <section className="section stack" aria-labelledby="paths">
        <h2 id="paths">Three paths to start</h2>
        <div className="paths">
          {PATHS.map((p) => (
            <div className="card path-card stack" key={p.name}>
              <h3>{p.name}</h3>
              <p className="muted">{p.text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="section stack" aria-labelledby="how">
        <h2 id="how">How learning works here</h2>
        <div className="features">
          <div className="stack">
            <h3>Lessons in order</h3>
            <p className="muted">Courses are split into modules, chapters and short lessons. Pick up exactly where you stopped.</p>
          </div>
          <div className="stack">
            <h3>Quizzes graded by the server</h3>
            <p className="muted">Your score is worked out on our side, so it cannot be changed from the browser.</p>
          </div>
          <div className="stack">
            <h3>Certificates you can verify</h3>
            <p className="muted">Finish all lessons and pass the quizzes to get a code that anyone can check.</p>
          </div>
        </div>
      </section>

      <section className="section stack" aria-labelledby="available">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2 id="available">Available courses</h2>
          <Link to="/courses">See all</Link>
        </div>
        <Async state={courses} retry={reload}>
          {(page) =>
            page.items.length === 0 ? (
              <Empty title="Courses are on the way">
                <p className="muted">The first courses are being written. Create an account and you will see them here when they open.</p>
              </Empty>
            ) : (
              <div className="grid">
                {page.items.map((c) => (
                  <Link key={c.id} to={`/courses/${c.slug}`} className="card card-link">
                    <div className="row">
                      <span className="pill">{levelLabel(c.level)}</span>
                      {c.is_free && <span className="pill pill-free">Free</span>}
                    </div>
                    <h3>{c.title}</h3>
                    {c.description && <p className="muted">{c.description}</p>}
                  </Link>
                ))}
              </div>
            )
          }
        </Async>
      </section>
    </div>
  );
}

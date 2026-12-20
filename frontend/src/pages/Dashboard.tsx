import { Async, ButtonLink, Empty, Progress } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { useAuth } from "../lib/auth.tsx";
import { levelLabel, plural } from "../lib/format.ts";
import { Link, useTitle } from "../lib/router.tsx";
import type { Dashboard as Data } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

export function Dashboard() {
  useTitle("My learning");
  const { user } = useAuth();
  const [data, reload] = useAsync(() => api.get<Data>("/me/dashboard"), []);

  return (
    <div className="stack-lg">
      <h1>Welcome back, {user?.display_name}</h1>
      <Async state={data} retry={reload}>
        {(d) => (
          <>
            <div className="stats">
              <div className="card stat"><strong>{d.completed_lessons_total}</strong>lessons completed</div>
              <div className="card stat"><strong>{d.streak_days}</strong>{d.streak_days === 1 ? "day" : "days"} in a row</div>
              <div className="card stat">
                <strong>{d.quiz_summary.passed}/{d.quiz_summary.attempts}</strong>quiz attempts passed
              </div>
            </div>
            <section className="stack" aria-labelledby="mine">
              <h2 id="mine">Your courses</h2>
              {d.enrollments.length === 0 ? (
                <Empty title="You have not enrolled yet">
                  <p className="muted">Pick a course and start with the first lesson.</p>
                  <ButtonLink to="/courses" variant="primary">Browse courses</ButtonLink>
                </Empty>
              ) : (
                d.enrollments.map((e) => (
                  <div className="card course-row" key={e.course_id}>
                    <div className="stack" style={{ gap: 8 }}>
                      <h3><Link to={`/courses/${e.slug}`}>{e.title}</Link></h3>
                      <span className="muted">
                        {levelLabel(e.level)} · {plural(e.completed_lessons, "lesson")} of {e.total_lessons} done
                      </span>
                      <Progress percent={e.percent} label={`${e.title} progress`} />
                    </div>
                    {e.resume_lesson_id && (
                      <ButtonLink to={`/lessons/${e.resume_lesson_id}`} variant="primary" small>
                        {e.completed_lessons > 0 ? "Resume" : "Start"}
                      </ButtonLink>
                    )}
                  </div>
                ))
              )}
            </section>
          </>
        )}
      </Async>
    </div>
  );
}

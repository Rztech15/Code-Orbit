import { useState, type ReactNode } from "react";

import { Alert, Async, Button, Empty } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { friendlyMessage } from "../lib/api-core.ts";
import { useAuth } from "../lib/auth.tsx";
import { paymentStatusLabel } from "../lib/billing-logic.ts";
import { formatRupees } from "../lib/format.ts";
import { Link, useLocation, useTitle } from "../lib/router.tsx";
import type { AdminPayment, Overview } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

function AdminNav({ admin }: { admin: boolean }) {
  const { path } = useLocation();
  const tabs = [
    ...(admin ? [{ to: "/admin", label: "Overview" }] : []),
    { to: "/admin/courses", label: "Courses" },
    ...(admin ? [{ to: "/admin/payments", label: "Payments" }, { to: "/admin/plans", label: "Plans" }] : []),
  ];
  return (
    <nav className="tabs" aria-label="Admin">
      {tabs.map(({ to, label }) => (
        <Link key={to} to={to} aria-current={path === to || path.startsWith(`${to}/`) ? "page" : undefined}>
          {label}
        </Link>
      ))}
    </nav>
  );
}

/** Staff-only screens. This guard is a convenience: every admin request is checked again on the server. */
export function AdminOnly({ children, staff = false }: { children: ReactNode; staff?: boolean }) {
  const { user } = useAuth();
  const isAdmin = !!user && user.roles.some((r) => r === "admin" || r === "super_admin");
  const isStaff = isAdmin || (!!user && user.roles.includes("instructor"));
  if (!(staff ? isStaff : isAdmin)) {
    return (
      <div className="auth stack-lg">
        <h1>Not available</h1>
        <p className="muted">This area is for administrators.</p>
      </div>
    );
  }
  return (
    <div className="stack-lg">
      <AdminNav admin={isAdmin} />
      {children}
    </div>
  );
}

export function AdminOverview() {
  useTitle("Admin overview");
  const [data, reload] = useAsync(() => api.get<Overview>("/admin/reports/overview"), []);
  const [pending] = useAsync(() => api.get<AdminPayment[]>("/admin/payments?status=pending"), []);
  const rows: [keyof Overview, string][] = [
    ["users", "Users"],
    ["active_users", "Active users"],
    ["enrollments", "Enrollments"],
    ["published_courses", "Published courses"],
    ["published_lessons", "Published lessons"],
    ["lesson_completions", "Lessons completed"],
    ["quiz_attempts", "Quiz attempts"],
    ["code_submissions", "Code submissions"],
    ["unanswered_questions", "Assistant questions with no answer"],
  ];
  return (
    <div className="stack-lg">
      <h1>Overview</h1>
      {pending.status === "ready" && pending.data.length > 0 && (
        <Alert kind="ok">
          {pending.data.length} payment{pending.data.length === 1 ? " is" : "s are"} waiting. <Link to="/admin/payments">Review them</Link>
        </Alert>
      )}
      <Async state={data} retry={reload}>
        {(o) => (
          <div className="stats">
            {rows.map(([key, label]) => (
              <div className="card stat" key={key}>
                <strong>{o[key]}</strong>
                {label}
              </div>
            ))}
          </div>
        )}
      </Async>
      <p className="muted">These counts are read from the database when the page opens.</p>
    </div>
  );
}

const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function AdminPayments() {
  useTitle("Review payments");
  const [filter, setFilter] = useState<"pending" | "all">("pending");
  const [list, reload] = useAsync(() => api.get<AdminPayment[]>(`/admin/payments${filter === "pending" ? "?status=pending" : ""}`), [filter]);

  return (
    <div className="stack-lg">
      <h1>Payments</h1>
      <div className="row" role="group" aria-label="Show">
        <Button small variant={filter === "pending" ? "primary" : "secondary"} aria-pressed={filter === "pending"} onClick={() => setFilter("pending")}>
          Waiting
        </Button>
        <Button small variant={filter === "all" ? "primary" : "secondary"} aria-pressed={filter === "all"} onClick={() => setFilter("all")}>
          All
        </Button>
      </div>
      <p className="muted">
        Open the Easypaisa app, find the transaction ID below, and check that the amount matches and the money arrived. Approve only after that.
      </p>
      <Async state={list} retry={reload}>
        {(items) =>
          items.length === 0 ? (
            <Empty title={filter === "pending" ? "Nothing is waiting" : "No payments yet"} />
          ) : (
            <ul className="stack plain-list" style={{ listStyle: "none", padding: 0 }}>
              {items.map((p) => (
                <PaymentRow key={p.id} p={p} onDone={reload} />
              ))}
            </ul>
          )
        }
      </Async>
    </div>
  );
}

function PaymentRow({ p, onDone }: { p: AdminPayment; onDone: () => void }) {
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const review = async (outcome: "approved" | "rejected") => {
    if (outcome === "rejected" && !reason.trim()) {
      setError("Give the student a reason.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.post(`/admin/payments/${p.id}/review`, { outcome, reason: outcome === "rejected" ? reason.trim() : null });
      onDone();
    } catch (e) {
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="card stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <strong>
          {p.student_name} · {p.plan_name} · {formatRupees(p.amount_minor)}
        </strong>
        <span className={`pill ${p.status === "paid" ? "pill-free" : ""}`}>{paymentStatusLabel(p.status)}</span>
      </div>
      <dl className="facts">
        <div><dt>Transaction ID</dt><dd className="mono">{p.provider_reference}</dd></div>
        <div><dt>Paid from</dt><dd className="mono">{p.sender_number ?? "Not given"}</dd></div>
        <div><dt>Sent</dt><dd>{when(p.created_at)}</dd></div>
      </dl>
      {p.reason && <p className="muted">Reason given: {p.reason}</p>}
      {error && <Alert kind="error">{error}</Alert>}
      {p.status === "pending" &&
        (rejecting ? (
          <div className="stack">
            <label htmlFor={`r-${p.id}`}>Reason shown to the student</label>
            <input id={`r-${p.id}`} className="input" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
            <div className="row">
              <Button variant="primary" disabled={busy} onClick={() => review("rejected")}>Reject payment</Button>
              <Button variant="quiet" disabled={busy} onClick={() => setRejecting(false)}>Cancel</Button>
            </div>
          </div>
        ) : (
          <div className="row">
            <Button variant="primary" disabled={busy} onClick={() => review("approved")}>{busy ? "Saving…" : "Approve"}</Button>
            <Button disabled={busy} onClick={() => setRejecting(true)}>Reject…</Button>
          </div>
        ))}
    </li>
  );
}

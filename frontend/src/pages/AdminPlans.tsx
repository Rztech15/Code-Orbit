import { useState, type FormEvent } from "react";

import { Alert, Async, Button, Empty, Field } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { fieldProblems, friendlyMessage } from "../lib/api-core.ts";
import { intervalLabel, rupeesToMinor } from "../lib/billing-logic.ts";
import { formatRupees } from "../lib/format.ts";
import { useTitle } from "../lib/router.tsx";
import { slugify, validSlug } from "../lib/slug.ts";
import type { AdminPlan } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

export function AdminPlans() {
  useTitle("Plans");
  const [plans, reload] = useAsync(() => api.get<AdminPlan[]>("/admin/plans"), []);
  const [adding, setAdding] = useState(false);

  return (
    <div className="stack-lg">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h1>Plans</h1>
        {!adding && <Button variant="primary" onClick={() => setAdding(true)}>New plan</Button>}
      </div>
      <p className="muted">Students see active plans on the Premium page. A new price applies to future payments only. Each payment keeps the amount it was made for.</p>
      {adding && <NewPlan onDone={() => { setAdding(false); reload(); }} onCancel={() => setAdding(false)} />}
      <Async state={plans} retry={reload}>
        {(list) =>
          list.length === 0 ? (
            <Empty title="No plans yet"><p className="muted">Create a monthly plan to start. Students cannot pay until one is active.</p></Empty>
          ) : (
            <ul className="stack plain-list" style={{ listStyle: "none", padding: 0 }}>
              {list.map((p) => <PlanRow key={p.id} plan={p} onDone={reload} />)}
            </ul>
          )
        }
      </Async>
    </div>
  );
}

function PlanRow({ plan, onDone }: { plan: AdminPlan; onDone: () => void }) {
  const [price, setPrice] = useState(String(Math.round(plan.price_minor / 100)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const minor = rupeesToMinor(price);

  const patch = async (body: Record<string, unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await api.patch(`/admin/plans/${plan.id}`, body);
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
        <strong>{plan.name} <span className="muted">· {formatRupees(plan.price_minor)} {intervalLabel(plan.interval)}</span></strong>
        <span className={`pill ${plan.is_active ? "pill-free" : ""}`}>{plan.is_active ? "Active" : "Hidden"}</span>
      </div>
      {error && <Alert kind="error">{error}</Alert>}
      <div className="row" style={{ alignItems: "flex-end" }}>
        <div style={{ maxWidth: 200 }}>
          <Field label="Price (Rs)" inputMode="numeric" value={price} onChange={(e) => setPrice(e.target.value)} error={minor === null ? "Whole rupees, like 1500." : null} />
        </div>
        <Button disabled={busy || minor === null || minor === plan.price_minor} onClick={() => minor !== null && patch({ price_minor: minor })}>Save price</Button>
        <Button disabled={busy} onClick={() => patch({ is_active: !plan.is_active })}>{plan.is_active ? "Hide from students" : "Show to students"}</Button>
      </div>
    </li>
  );
}

function NewPlan({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [keyEdited, setKeyEdited] = useState(false);
  const [price, setPrice] = useState("");
  const [interval, setInterval_] = useState<"month" | "year">("month");
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const found: Record<string, string> = {};
    const minor = rupeesToMinor(price);
    if (!name.trim()) found.name = "Enter a name.";
    if (!validSlug(key)) found.key = "Use lower-case letters, numbers and single hyphens.";
    if (minor === null) found.price_minor = "Whole rupees, like 1500.";
    setProblems(found);
    setError(null);
    if (Object.keys(found).length || minor === null) return;
    setBusy(true);
    try {
      await api.post("/admin/plans", { key, name: name.trim(), price_minor: minor, currency: "PKR", interval });
      onDone();
    } catch (err) {
      const f = fieldProblems(err);
      if (Object.keys(f).length) setProblems(f);
      else setError(friendlyMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card form" onSubmit={submit} noValidate>
      <h2>New plan</h2>
      {error && <Alert kind="error">{error}</Alert>}
      <Field label="Name" value={name} onChange={(e) => { setName(e.target.value); if (!keyEdited) setKey(slugify(e.target.value)); }} error={problems.name} />
      <Field label="Short key" hint="Used internally. Cannot be changed later." value={key} onChange={(e) => { setKey(e.target.value); setKeyEdited(true); }} error={problems.key} />
      <Field label="Price (Rs)" inputMode="numeric" value={price} onChange={(e) => setPrice(e.target.value)} error={problems.price_minor} />
      <div className="field">
        <label htmlFor="np-interval">Lasts</label>
        <select id="np-interval" className="input" value={interval} onChange={(e) => setInterval_(e.target.value as "month" | "year")}>
          <option value="month">30 days</option>
          <option value="year">365 days</option>
        </select>
      </div>
      <div className="row">
        <Button type="submit" variant="primary" disabled={busy}>{busy ? "Creating…" : "Create plan"}</Button>
        <Button type="button" variant="quiet" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

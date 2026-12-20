import { useState, type FormEvent } from "react";

import { Alert, Async, Button, ButtonLink, Empty, Field } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { friendlyMessage, fieldProblems } from "../lib/api-core.ts";
import { useAuth } from "../lib/auth.tsx";
import { intervalLabel, paymentStatusLabel, validateSenderNumber, validateTransactionId } from "../lib/billing-logic.ts";
import { formatRupees } from "../lib/format.ts";
import { Link, useTitle } from "../lib/router.tsx";
import type { Instructions, Payment, Plan, SubscriptionState } from "../lib/types.ts";
import { useAsync } from "../lib/useAsync.ts";

const date = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

export function Pricing() {
  useTitle("Premium");
  const { status } = useAuth();
  const authed = status === "authed";
  const [plans, reloadPlans] = useAsync(() => api.get<Plan[]>("/plans"), []);
  const [sub, reloadSub] = useAsync(() => (authed ? api.get<SubscriptionState>("/me/subscription") : Promise.resolve(null)), [authed]);
  const [payments, reloadPayments] = useAsync(() => (authed ? api.get<Payment[]>("/me/payments") : Promise.resolve([])), [authed]);
  const [chosen, setChosen] = useState<Plan | null>(null);

  return (
    <div className="stack-lg">
      <div className="stack">
        <h1>Premium</h1>
        <p className="lede">Premium unlocks the premium courses. You pay once for a period and it ends by itself. Nothing renews automatically.</p>
      </div>

      {sub.status === "ready" && sub.data?.active && (
        <Alert kind="ok">
          Your {sub.data.plan_name} plan is active{sub.data.expires_at ? ` until ${date(sub.data.expires_at)}` : ""}. Paying again adds time to the end of it.
        </Alert>
      )}

      <Async state={plans} retry={reloadPlans}>
        {(list) =>
          list.length === 0 ? (
            <Empty title="No plans are open right now">
              <p className="muted">Check back soon. Free courses stay free.</p>
            </Empty>
          ) : (
            <div className="grid">
              {list.map((p) => (
                <div className={`card stack${chosen?.id === p.id ? " card-chosen" : ""}`} key={p.id}>
                  <h3>{p.name}</h3>
                  <p>
                    <strong className="price">{formatRupees(p.price_minor)}</strong> <span className="muted">{intervalLabel(p.interval)}</span>
                  </p>
                  {authed ? (
                    <Button variant={chosen?.id === p.id ? "secondary" : "primary"} onClick={() => setChosen(p)} aria-pressed={chosen?.id === p.id}>
                      {chosen?.id === p.id ? "Selected" : "Choose this plan"}
                    </Button>
                  ) : (
                    <ButtonLink to="/login?next=%2Fpremium" variant="primary">Log in to pay</ButtonLink>
                  )}
                </div>
              ))}
            </div>
          )
        }
      </Async>

      {authed && chosen && (
        <PayPanel
          key={chosen.id}
          plan={chosen}
          onSubmitted={() => {
            reloadPayments();
            reloadSub();
          }}
        />
      )}

      {authed && (
        <section className="stack" aria-labelledby="history">
          <h2 id="history">Your payments</h2>
          <Async state={payments} retry={reloadPayments}>
            {(list) =>
              list.length === 0 ? (
                <p className="muted">No payments yet.</p>
              ) : (
                <ul className="stack plain-list" style={{ listStyle: "none", padding: 0 }}>
                  {list.map((p) => (
                    <li className="card stack" key={p.id} style={{ gap: 6 }}>
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <strong>{p.plan_name} · {formatRupees(p.amount_minor)}</strong>
                        <span className={`pill ${p.status === "paid" ? "pill-free" : ""}`}>{paymentStatusLabel(p.status)}</span>
                      </div>
                      <span className="muted">
                        Transaction {p.provider_reference} · sent {date(p.created_at)}
                      </span>
                      {p.status === "failed" && p.reason && <span className="muted">Reason: {p.reason}</span>}
                      {p.status === "pending" && <span className="muted">We check each payment by hand in the Easypaisa app. This can take a few hours.</span>}
                    </li>
                  ))}
                </ul>
              )
            }
          </Async>
        </section>
      )}
    </div>
  );
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      small
      type="button"
      aria-label={label}
      onClick={() => {
        navigator.clipboard?.writeText(text).then(
          () => {
            setDone(true);
            setTimeout(() => setDone(false), 1500);
          },
          () => undefined, // Clipboard can be refused. The number stays visible to copy by hand.
        );
      }}
    >
      {done ? "Copied" : "Copy"}
    </Button>
  );
}

function PayPanel({ plan, onSubmitted }: { plan: Plan; onSubmitted: () => void }) {
  const [info] = useAsync(() => api.get<Instructions>("/billing/instructions"), []);
  const [tid, setTid] = useState("");
  const [sender, setSender] = useState("");
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const found: Record<string, string> = {};
    const t = validateTransactionId(tid);
    const s = validateSenderNumber(sender);
    if (t) found.transaction_id = t;
    if (s) found.sender_number = s;
    setProblems(found);
    setError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await api.post("/payments", { plan_id: plan.id, transaction_id: tid, sender_number: sender.trim() || null });
      setSent(true);
      onSubmitted();
    } catch (err) {
      const fields = fieldProblems(err);
      if (Object.keys(fields).length) setProblems(fields);
      else setError(friendlyMessage(err));
    } finally {
      setBusy(false);
    }
  };

  if (sent) {
    return <Alert kind="ok">Payment sent for review. Premium starts when we approve it. You can follow it under "Your payments".</Alert>;
  }

  return (
    <section className="card stack-lg" aria-labelledby="pay">
      <h2 id="pay">Pay for {plan.name}</h2>
      <Async state={info}>
        {(i) =>
          !i.available ? (
            <Alert kind="error">Payments are not switched on yet. Please check back later.</Alert>
          ) : (
            <>
              <ol className="stack">
                <li>
                  Send exactly <strong>{formatRupees(plan.price_minor)}</strong> by Easypaisa to:
                  <div className="pay-box">
                    <div>
                      <span className="mono pay-number">{i.account_number}</span>
                      <span className="muted">{i.account_title}</span>
                    </div>
                    <CopyButton text={i.account_number} label="Copy account number" />
                  </div>
                </li>
                {i.steps.map((s) => <li key={s}>{s}</li>)}
                <li>Copy the transaction ID from your receipt and enter it below.</li>
              </ol>
              <form className="stack" onSubmit={submit} noValidate>
                {error && <Alert kind="error">{error}</Alert>}
                <Field label="Transaction ID" value={tid} onChange={(e) => setTid(e.target.value)} error={problems.transaction_id} autoComplete="off" />
                <Field
                  label="Number you paid from (optional)"
                  inputMode="tel"
                  value={sender}
                  onChange={(e) => setSender(e.target.value)}
                  error={problems.sender_number}
                  hint="Helps us find your payment faster."
                />
                <div><Button type="submit" variant="primary" disabled={busy}>{busy ? "Sending…" : "Send for review"}</Button></div>
              </form>
              {(i.support_whatsapp || i.support_email) && (
                <p className="muted">
                  Problem with a payment? {i.support_whatsapp && <>WhatsApp <span className="mono">{i.support_whatsapp}</span></>}
                  {i.support_whatsapp && i.support_email && " or "}
                  {i.support_email && <>email <span className="mono">{i.support_email}</span></>}.
                </p>
              )}
            </>
          )
        }
      </Async>
      <p className="muted">
        We never ask for your Easypaisa PIN or password. Only send the transaction ID. <Link to="/courses">Browse courses</Link>
      </p>
    </section>
  );
}

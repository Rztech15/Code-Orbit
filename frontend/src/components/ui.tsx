import { useId, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from "react";

import { friendlyMessage } from "../lib/api-core.ts";
import { Link } from "../lib/router.tsx";
import type { AsyncState } from "../lib/useAsync.ts";

export function Button({
  variant = "secondary",
  small,
  className = "",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "quiet"; small?: boolean }) {
  const classes = ["btn", variant === "primary" && "btn-primary", variant === "quiet" && "btn-quiet", small && "btn-small", className];
  return <button {...rest} className={classes.filter(Boolean).join(" ")} />;
}

export function ButtonLink({
  to,
  variant = "secondary",
  small,
  children,
}: {
  to: string;
  variant?: "primary" | "secondary" | "quiet";
  small?: boolean;
  children: ReactNode;
}) {
  const classes = ["btn", variant === "primary" && "btn-primary", variant === "quiet" && "btn-quiet", small && "btn-small"];
  return (
    <Link to={to} className={classes.filter(Boolean).join(" ")}>
      {children}
    </Link>
  );
}

export function Field({
  label,
  error,
  hint,
  ...input
}: { label: string; error?: string | null; hint?: string } & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  const describedBy = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") || undefined;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} className="input" aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...input} />
      {hint && !error && (
        <span id={`${id}-hint`} className="hint">
          {hint}
        </span>
      )}
      {error && (
        <span id={`${id}-error`} className="field-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}

export function Alert({ kind, children }: { kind: "error" | "ok"; children: ReactNode }) {
  return (
    <div className={`alert alert-${kind}`} role={kind === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function Progress({ percent, label }: { percent: number; label: string }) {
  return (
    <div className="progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
      <span style={{ width: `${Math.min(100, Math.max(0, percent))}%` }} />
    </div>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="stack" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" />
      ))}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className="stack">
      <Alert kind="error">{friendlyMessage(error)}</Alert>
      {onRetry && (
        <div>
          <Button small onClick={onRetry}>
            Try again
          </Button>
        </div>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children}
    </div>
  );
}

/** Shows loading, error or the data. */
export function Async<T>({ state, retry, children }: { state: AsyncState<T>; retry?: () => void; children: (data: T) => ReactNode }) {
  if (state.status === "loading") return <Loading />;
  if (state.status === "error") return <ErrorBox error={state.error} onRetry={retry} />;
  return <>{children(state.data)}</>;
}

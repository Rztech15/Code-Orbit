import { useEffect, useState, type FormEvent } from "react";

import { Alert, Button, Field } from "../components/ui.tsx";
import { api } from "../lib/api.ts";
import { ApiError, fieldProblems, friendlyMessage } from "../lib/api-core.ts";
import { useAuth } from "../lib/auth.tsx";
import { safeNext } from "../lib/route-match.ts";
import { Link, useNavigate, useSearchParams, useTitle } from "../lib/router.tsx";
import { validateDisplayName, validateEmail, validateNewPassword } from "../lib/validation.ts";
import type { MessageOut } from "../lib/types.ts";

type Problems = Record<string, string>;

export function Login() {
  useTitle("Log in");
  const { login } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problems, setProblems] = useState<Problems>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const verified = params.get("verified") === "1";
  const reset = params.get("reset") === "1";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const found: Problems = {};
    const emailProblem = validateEmail(email);
    if (emailProblem) found.email = emailProblem;
    if (!password) found.password = "Enter your password.";
    setProblems(found);
    setError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await login(email, password);
      navigate(safeNext(params.get("next")), { replace: true });
    } catch (e) {
      if (e instanceof ApiError && e.code === "email_not_verified") {
        setError("Verify your email first. Open the link we sent you, then log in.");
      } else {
        setError(friendlyMessage(e));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth stack-lg">
      <h1>Log in</h1>
      {verified && <Alert kind="ok">Email verified. You can log in now.</Alert>}
      {reset && <Alert kind="ok">Password changed. Log in with the new one.</Alert>}
      <form className="card form" onSubmit={submit} noValidate>
        {error && <Alert kind="error">{error}</Alert>}
        <Field label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} error={problems.email} />
        <Field
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={problems.password}
        />
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? "Logging in…" : "Log in"}
        </Button>
        <Link to="/forgot-password">Forgot your password?</Link>
      </form>
      <p className="muted">
        New here? <Link to="/register">Create an account</Link>
      </p>
    </div>
  );
}

export function Register() {
  useTitle("Create account");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problems, setProblems] = useState<Problems>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const found: Problems = {};
    const n = validateDisplayName(name);
    const m = validateEmail(email);
    const p = validateNewPassword(password);
    if (n) found.display_name = n;
    if (m) found.email = m;
    if (p) found.password = p;
    setProblems(found);
    setError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await api.post<MessageOut>("/auth/register", { email: email.trim(), password, display_name: name.trim() });
      setDone(true);
    } catch (e) {
      const fields = fieldProblems(e);
      if (Object.keys(fields).length) setProblems(fields);
      else setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (done) {
    return (
      <div className="auth stack-lg">
        <h1>Check your email</h1>
        <Alert kind="ok">
          We sent a link to {email.trim()}. Open it to verify your account, then <Link to="/login">log in</Link>.
        </Alert>
        <p className="muted">No email after a few minutes? Check your spam folder.</p>
      </div>
    );
  }

  return (
    <div className="auth stack-lg">
      <h1>Create your account</h1>
      <form className="card form" onSubmit={submit} noValidate>
        {error && <Alert kind="error">{error}</Alert>}
        <Field label="Name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} error={problems.display_name} />
        <Field label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} error={problems.email} />
        <Field
          label="Password"
          type="password"
          autoComplete="new-password"
          hint="At least 8 characters."
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={problems.password}
        />
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? "Creating…" : "Create account"}
        </Button>
      </form>
      <p className="muted">
        Already have an account? <Link to="/login">Log in</Link>
      </p>
    </div>
  );
}

export function VerifyEmail() {
  useTitle("Verify email");
  const [params] = useSearchParams();
  const token = params.get("token");
  const [state, setState] = useState<"working" | "ok" | "failed">(token ? "working" : "failed");
  const [message, setMessage] = useState<string | null>(token ? null : "This link is missing its token. Open the link from your email again.");

  useEffect(() => {
    if (!token) return;
    let live = true;
    api.post("/auth/verify-email", { token }).then(
      () => live && setState("ok"),
      (e: unknown) => {
        if (!live) return;
        setState("failed");
        setMessage(friendlyMessage(e));
      },
    );
    return () => {
      live = false;
    };
  }, [token]);

  return (
    <div className="auth stack-lg">
      <h1>Verify email</h1>
      {state === "working" && <p className="muted">Checking your link…</p>}
      {state === "ok" && (
        <>
          <Alert kind="ok">Your email is verified.</Alert>
          <Link to="/login?verified=1">Log in</Link>
        </>
      )}
      {state === "failed" && <Alert kind="error">{message}</Alert>}
    </div>
  );
}

export function ForgotPassword() {
  useTitle("Reset password");
  const [email, setEmail] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const p = validateEmail(email);
    setProblem(p);
    setError(null);
    if (p) return;
    setBusy(true);
    try {
      await api.post("/auth/forgot-password", { email: email.trim() });
      setSent(true);
    } catch (e) {
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth stack-lg">
      <h1>Reset your password</h1>
      {sent ? (
        <Alert kind="ok">If an account uses that email, a reset link is on its way. The link works once.</Alert>
      ) : (
        <form className="card form" onSubmit={submit} noValidate>
          {error && <Alert kind="error">{error}</Alert>}
          <Field label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} error={problem} />
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "Sending…" : "Send reset link"}
          </Button>
        </form>
      )}
      <Link to="/login">Back to log in</Link>
    </div>
  );
}

export function ResetPassword() {
  useTitle("Choose a new password");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get("token");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(token ? null : "This link is missing its token. Open the link from your email again.");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const p = validateNewPassword(password);
    setProblem(p);
    setError(null);
    if (p || !token) return;
    setBusy(true);
    try {
      await api.post("/auth/reset-password", { token, new_password: password });
      navigate("/login?reset=1", { replace: true });
    } catch (e) {
      setError(friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth stack-lg">
      <h1>Choose a new password</h1>
      <form className="card form" onSubmit={submit} noValidate>
        {error && <Alert kind="error">{error}</Alert>}
        <Field
          label="New password"
          type="password"
          autoComplete="new-password"
          hint="At least 8 characters."
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={problem}
        />
        <Button type="submit" variant="primary" disabled={busy || !token}>
          {busy ? "Saving…" : "Save password"}
        </Button>
      </form>
    </div>
  );
}

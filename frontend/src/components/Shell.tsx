import type { ReactNode } from "react";

import { useAuth } from "../lib/auth.tsx";
import { Link, useLocation, useNavigate } from "../lib/router.tsx";
import { useTheme } from "../lib/theme.ts";
import { api } from "../lib/api.ts";
import { Button, ButtonLink } from "./ui.tsx";

function Mark() {
  return (
    <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true">
      <ellipse cx="16" cy="16" rx="12" ry="5.5" fill="none" stroke="var(--accent)" strokeWidth="2" transform="rotate(-25 16 16)" />
      <circle cx="16" cy="16" r="4.2" fill="var(--accent)" />
    </svg>
  );
}

function ThemeToggle() {
  const [theme, setTheme] = useTheme();
  const { user } = useAuth();
  const next = theme === "dark" ? "light" : "dark";
  const change = () => {
    setTheme(next);
    // Remember the choice on the account too. A failure only means it is not synced.
    if (user) void api.patch("/me", { theme_preference: next }).catch(() => undefined);
  };
  return (
    <button type="button" className="icon-btn" onClick={change} aria-label={`Switch to ${next} theme`} title={`Switch to ${next} theme`}>
      {theme === "dark" ? (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      ) : (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
        </svg>
      )}
    </button>
  );
}

function NavLink({ to, children }: { to: string; children: ReactNode }) {
  const { path } = useLocation();
  const active = path === to || (to !== "/" && path.startsWith(`${to}/`));
  return (
    <Link to={to} aria-current={active ? "page" : undefined}>
      {children}
    </Link>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { status, user, logout } = useAuth();
  const navigate = useNavigate();

  const signOut = async () => {
    try {
      await logout();
    } finally {
      navigate("/");
    }
  };

  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <div className="wrap topbar-inner">
          <Link to="/" className="brand">
            <Mark />
            CodeOrbit
          </Link>
          <nav className="nav" aria-label="Main">
            <NavLink to="/courses">Courses</NavLink>
            <NavLink to="/premium">Premium</NavLink>
            {status === "authed" && <NavLink to="/dashboard">My learning</NavLink>}
            {status === "authed" && <NavLink to="/projects">Projects</NavLink>}
            {user?.roles.some((r) => r === "admin" || r === "super_admin" || r === "instructor") && <NavLink to={user.roles.includes("instructor") && !user.roles.some((r) => r === "admin" || r === "super_admin") ? "/admin/courses" : "/admin"}>Admin</NavLink>}
          </nav>
          <div className="topbar-actions">
            <ThemeToggle />
            {status === "authed" && user ? (
              <>
                <span className="muted" style={{ maxWidth: 160, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {user.display_name}
                </span>
                <Button small onClick={signOut}>
                  Log out
                </Button>
              </>
            ) : status === "anon" ? (
              <>
                <ButtonLink to="/login" small variant="quiet">
                  Log in
                </ButtonLink>
                <ButtonLink to="/register" small variant="primary">
                  Create account
                </ButtonLink>
              </>
            ) : null}
          </div>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="wrap page">
        {children}
      </main>
      <footer className="footer">
        <div className="wrap row">
          <span>CodeOrbit. Learn. Code. Build. Master.</span>
          <span>Python · C++ · Web Development · <Link to="/verify">Verify a certificate</Link></span>
        </div>
      </footer>
    </>
  );
}

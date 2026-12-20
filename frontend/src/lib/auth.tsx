import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, setSessionLostHandler } from "./api.ts";
import { ApiError } from "./api-core.ts";
import { applyTheme } from "./theme.ts";
import type { User } from "./types.ts";

type Status = "loading" | "authed" | "anon";

interface AuthValue {
  status: Status;
  user: User | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
  isStaff: boolean;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<Status>("loading");

  const adopt = useCallback((next: User | null) => {
    setUser(next);
    setStatus(next ? "authed" : "anon");
    if (next) applyTheme(next.theme_preference);
  }, []);

  const reload = useCallback(async () => {
    try {
      adopt(await api.get<User>("/me"));
    } catch (error) {
      // 401 just means "not signed in". Anything else leaves the visitor signed out rather than blocking the page.
      if (!(error instanceof ApiError) || error.status !== 401) console.warn("Could not load the account", error);
      adopt(null);
    }
  }, [adopt]);

  useEffect(() => {
    setSessionLostHandler(() => adopt(null));
    void reload();
    return () => setSessionLostHandler(null);
  }, [adopt, reload]);

  const login = useCallback(
    async (email: string, password: string) => {
      await api.post("/auth/login", { email: email.trim(), password });
      adopt(await api.get<User>("/me"));
    },
    [adopt],
  );

  const logout = useCallback(async () => {
    try {
      await api.post("/auth/logout");
    } finally {
      adopt(null);
    }
  }, [adopt]);

  const value = useMemo<AuthValue>(
    () => ({
      status,
      user,
      login,
      logout,
      reload,
      isStaff: !!user && user.roles.some((r) => r === "admin" || r === "super_admin" || r === "instructor"),
    }),
    [status, user, login, logout, reload],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("AuthProvider is missing");
  return value;
}

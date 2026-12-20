import { useCallback, useState } from "react";

export type Theme = "dark" | "light";
const KEY = "codeorbit-theme";

export function readTheme(): Theme {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* storage can be blocked; the theme still applies for this visit */
  }
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#071F1D" : "#F5F7F6");
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setState] = useState<Theme>(readTheme);
  const set = useCallback((next: Theme) => {
    applyTheme(next);
    setState(next);
  }, []);
  return [theme, set];
}

export type Params = Record<string, string>;

function segments(path: string): string[] {
  return path.split("/").filter(Boolean);
}

/** Matches "/courses/:slug" against "/courses/python-basics". Returns the params or null. */
export function matchRoute(pattern: string, path: string): Params | null {
  const want = segments(pattern);
  const have = segments(path);
  if (want.length !== have.length) return null;
  const params: Params = {};
  for (let i = 0; i < want.length; i++) {
    const w = want[i]!;
    const h = have[i]!;
    if (w.startsWith(":")) {
      try {
        params[w.slice(1)] = decodeURIComponent(h);
      } catch {
        return null; // a malformed %-sequence never matches
      }
    } else if (w !== h) {
      return null;
    }
  }
  return params;
}

/** Only same-site paths are allowed as a post-login destination, so "?next=" cannot send people elsewhere. */
export function safeNext(next: string | null | undefined, fallback = "/dashboard"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\") || /[\u0000-\u001f]/.test(next)) {
    return fallback;
  }
  return next;
}

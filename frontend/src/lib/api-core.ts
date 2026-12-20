// The API client. It has no React in it, so it can be tested with a fake fetch.

export interface FieldProblem {
  field: string;
  message: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: FieldProblem[];
  readonly retryAfter: number | null;

  constructor(status: number, code: string, message: string, details: FieldProblem[] = [], retryAfter: number | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.retryAfter = retryAfter;
  }
}

export type Fetcher = (input: string, init?: RequestInit) => Promise<Response>;

export interface ClientOptions {
  base: string;
  fetcher?: Fetcher;
  /** Called when a signed-in session could not be renewed. */
  onSessionLost?: () => void;
}

async function toApiError(res: Response): Promise<ApiError> {
  const retry = Number(res.headers.get("retry-after"));
  const retryAfter = Number.isFinite(retry) && retry > 0 ? retry : null;
  try {
    const body = (await res.json()) as { error?: { code?: string; message?: string; details?: FieldProblem[] } };
    const e = body.error;
    if (e && typeof e.message === "string") {
      return new ApiError(res.status, e.code ?? "error", e.message, e.details ?? [], retryAfter);
    }
  } catch {
    /* not JSON: fall through */
  }
  return new ApiError(res.status, "error", "Something went wrong. Try again.", [], retryAfter);
}

export function createClient(options: ClientOptions) {
  const fetcher: Fetcher = options.fetcher ?? ((input, init) => fetch(input, init));
  let refreshing: Promise<boolean> | null = null;

  async function send(method: string, path: string, body?: unknown): Promise<Response> {
    const headers: Record<string, string> = { accept: "application/json" };
    if (body !== undefined) headers["content-type"] = "application/json";
    try {
      return await fetcher(`${options.base}${path}`, {
        method,
        headers,
        credentials: "include", // the login cookies are HttpOnly; this script never sees a token
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError(0, "network", "Can't reach the server. Check your connection and try again.");
    }
  }

  /** One refresh at a time: several requests failing together share a single refresh call. */
  function refresh(): Promise<boolean> {
    refreshing ??= send("POST", "/auth/refresh")
      .then((res) => res.ok)
      .catch(() => false)
      .finally(() => {
        refreshing = null;
      });
    return refreshing;
  }

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    let res = await send(method, path, body);
    if (res.status === 401 && !path.startsWith("/auth/")) {
      if (await refresh()) {
        res = await send(method, path, body);
      } else {
        options.onSessionLost?.();
      }
    }
    if (!res.ok) throw await toApiError(res);
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  return {
    get: <T>(path: string) => request<T>("GET", path),
    post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
    put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
    patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
    del: <T>(path: string) => request<T>("DELETE", path),
  };
}

export type Client = ReturnType<typeof createClient>;

/** A message safe to show a person, whatever went wrong. */
export function friendlyMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Try again.";
  switch (error.code) {
    case "rate_limited": {
      const minutes = error.retryAfter ? Math.max(1, Math.ceil(error.retryAfter / 60)) : null;
      return minutes ? `Too many attempts. Try again in ${minutes} minute${minutes === 1 ? "" : "s"}.` : "Too many attempts. Try again later.";
    }
    case "csrf_blocked":
      return "Your request could not be verified. Reload the page and try again.";
    case "payload_too_large":
      return "That is too large to send.";
    default:
      return error.message;
  }
}

/** Problems keyed by field name, for showing messages next to inputs. */
export function fieldProblems(error: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (error instanceof ApiError) for (const d of error.details) out[d.field] ??= d.message;
  return out;
}

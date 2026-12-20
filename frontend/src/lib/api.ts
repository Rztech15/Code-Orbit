import { createClient } from "./api-core.ts";

const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env ?? {};
let onLost: (() => void) | null = null;

/** The one API client for the app. Requests go to the same site under /api/v1. */
export const api = createClient({
  base: `${env.VITE_API_BASE ?? ""}/api/v1`,
  onSessionLost: () => onLost?.(),
});

export function setSessionLostHandler(handler: (() => void) | null): void {
  onLost = handler;
}

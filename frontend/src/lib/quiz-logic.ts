import type { QuizQuestion } from "./types.ts";

/** What the student has entered so far: option ids for choice questions, text for fill-in-the-blank. */
export type Draft = Record<string, string[] | string>;

export function secondsLeft(deadlineIso: string | null, nowMs: number): number | null {
  if (!deadlineIso) return null;
  const end = Date.parse(deadlineIso);
  if (Number.isNaN(end)) return null;
  return Math.max(0, Math.ceil((end - nowMs) / 1000));
}

export function clock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

/** Toggle an option: single-choice replaces, multiple-choice adds or removes. */
export function pick(draft: Draft, q: QuizQuestion, optionId: string): Draft {
  if (q.type === "multiple") {
    const current = Array.isArray(draft[q.id]) ? (draft[q.id] as string[]) : [];
    const next = current.includes(optionId) ? current.filter((x) => x !== optionId) : [...current, optionId];
    return { ...draft, [q.id]: next };
  }
  return { ...draft, [q.id]: [optionId] };
}

export function isAnswered(q: QuizQuestion, draft: Draft): boolean {
  const a = draft[q.id];
  if (q.type === "fill_blank") return typeof a === "string" && a.trim() !== "";
  return Array.isArray(a) && a.length > 0;
}

export function unansweredCount(questions: QuizQuestion[], draft: Draft): number {
  return questions.filter((q) => !isAnswered(q, draft)).length;
}

/** The body sent to the server. Blank answers are left out; the server grades them as wrong. */
export function buildAnswers(questions: QuizQuestion[], draft: Draft): Record<string, string[] | string> {
  const out: Record<string, string[] | string> = {};
  for (const q of questions) {
    const a = draft[q.id];
    if (!isAnswered(q, draft) || a === undefined) continue;
    out[q.id] = typeof a === "string" ? a.trim() : a;
  }
  return out;
}

export function attemptsLabel(left: number | null): string {
  if (left === null) return "Unlimited attempts";
  return left === 1 ? "1 attempt left" : `${left} attempts left`;
}

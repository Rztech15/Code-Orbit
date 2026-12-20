const LEVELS: Record<string, string> = { beginner: "Beginner", intermediate: "Intermediate", advanced: "Advanced" };

export function levelLabel(level: string): string {
  return LEVELS[level] ?? level;
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** Whole rupees from paisa, for example 150000 becomes "Rs 1,500". */
export function formatRupees(minor: number): string {
  return `Rs ${Math.round(minor / 100).toLocaleString("en-US")}`;
}

export function minutesLabel(minutes: number | null): string | null {
  if (!minutes) return null;
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ""}`;
}

// Quick checks so people get instant feedback. The server repeats every check and has the last word.

export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;

export function validateEmail(value: string): string | null {
  const v = value.trim();
  if (!v) return "Enter your email address.";
  if (v.length > 320 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) return "Enter a valid email address.";
  return null;
}

export function validateNewPassword(value: string): string | null {
  if (value.length < PASSWORD_MIN) return `Use at least ${PASSWORD_MIN} characters.`;
  if (value.length > PASSWORD_MAX) return `Use at most ${PASSWORD_MAX} characters.`;
  return null;
}

export function validateDisplayName(value: string): string | null {
  const v = value.trim();
  if (!v) return "Enter your name.";
  if (v.length > 100) return "Use at most 100 characters.";
  return null;
}

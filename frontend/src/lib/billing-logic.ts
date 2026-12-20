// Same shape rules as the server (billing_logic.py). The server repeats every check; these only give quick feedback.

export function normalizeTransactionId(raw: string): string | null {
  const text = raw.replace(/[\s-]/g, "").toUpperCase();
  return /^[A-Z0-9]{6,30}$/.test(text) ? text : null;
}

export function normalizePkMobile(raw: string): string | null {
  let digits = raw.replace(/[\s-]/g, "");
  if (digits.startsWith("+92")) digits = "0" + digits.slice(3);
  else if (digits.startsWith("92") && digits.length === 12) digits = "0" + digits.slice(2);
  return /^03[0-9]{9}$/.test(digits) ? digits : null;
}

export function validateTransactionId(raw: string): string | null {
  if (!raw.trim()) return "Enter the transaction ID from your Easypaisa receipt.";
  if (!normalizeTransactionId(raw)) return "A transaction ID uses 6 to 30 letters and numbers. Copy it from the receipt.";
  return null;
}

/** The sender number is optional. Empty is fine. */
export function validateSenderNumber(raw: string): string | null {
  if (!raw.trim()) return null;
  return normalizePkMobile(raw) ? null : "Use a Pakistani mobile number like 0300 1234567.";
}

export function intervalLabel(interval: string | null): string {
  return interval === "year" ? "per year" : interval === "month" ? "per month" : "";
}

const STATUS: Record<string, string> = { pending: "Waiting for review", paid: "Approved", failed: "Rejected" };
export function paymentStatusLabel(status: string): string {
  return STATUS[status] ?? status;
}

/** Whole rupees typed by an admin, as paisa. Plans are whole rupees only. Returns null if it is not a valid price. */
export function rupeesToMinor(raw: string): number | null {
  const text = raw.replace(/[,\s]/g, "");
  if (!/^[0-9]{1,7}$/.test(text)) return null;
  const rupees = Number(text);
  return rupees >= 1 && rupees <= 1_000_000 ? rupees * 100 : null;
}

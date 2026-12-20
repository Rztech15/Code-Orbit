/** Quick feedback only. The server applies the real rules, including blocking private and local addresses. */
export function validateProjectUrl(raw: string): string | null {
  const url = raw.trim();
  if (!url) return "Add a link to your project.";
  if (/\s/.test(url)) return "The link cannot contain spaces.";
  if (url.length > 2000) return "The link is too long.";
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return "That is not a valid link.";
  }
  if (parsed.protocol !== "https:") return "The link must start with https://";
  if (!parsed.hostname.includes(".") || parsed.hostname === "localhost") return "Use a public link, such as a GitHub repository.";
  return null;
}

const STATUS: Record<string, string> = {
  submitted: "Waiting for review",
  approved: "Approved",
  changes_requested: "Changes requested",
};
export function submissionLabel(status: string): string {
  return STATUS[status] ?? status;
}

const CATEGORY: Record<string, string> = { python: "Python", cpp: "C++", web: "Web", general: "General" };
export function categoryLabel(category: string): string {
  return CATEGORY[category] ?? category;
}

/** Normalises what a person typed or pasted in the verify box. */
export function cleanCode(raw: string): string {
  return raw.trim().toUpperCase().replace(/\s+/g, "");
}

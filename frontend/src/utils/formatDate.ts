const SHORT_DATE_FORMAT = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
});

/**
 * Formats ISO timestamps (e.g. "2026-11-27T10:51:02+00:00") into a compact
 * readable date ("Nov 27, 2026") while passing relative labels ("2h ago") through.
 */
export function formatDisplayDate(raw: string | null | undefined): string {
  if (!raw) return "";
  const trimmed = raw.trim();
  if (!/^\d{4}-\d{2}-\d{2}(?:T|$)/.test(trimmed)) {
    return trimmed;
  }
  const parsed = new Date(trimmed);
  if (Number.isNaN(parsed.getTime())) {
    return trimmed;
  }
  return SHORT_DATE_FORMAT.format(parsed);
}

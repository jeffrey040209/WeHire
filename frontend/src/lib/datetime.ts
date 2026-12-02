/**
 * Backend timestamps arrive as "YYYY-MM-DD HH:MM:SS", already converted to Malaysia time
 * (backend/app/core/datetime_display.py). Format the text directly instead of building a
 * Date: the output is identical on server and client (no hydration mismatch) and is never
 * shifted into the viewer's own timezone.
 */
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const PATTERN = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/;

function parse(value?: string | null) {
  const match = value ? PATTERN.exec(value) : null;
  if (!match) return null;
  const [, year, month, day, hour, minute] = match;
  const hours = Number(hour);
  return { date: `${Number(day)} ${MONTHS[Number(month) - 1]} ${year}`, time: `${hours % 12 || 12}:${minute} ${hours < 12 ? "AM" : "PM"}` };
}

/** "2 Dec 2026" */
export function formatDate(value?: string | null, fallback = "—") {
  return parse(value)?.date ?? (value || fallback);
}

/** "10:12 AM" */
export function formatTime(value?: string | null, fallback = "") {
  return parse(value)?.time ?? fallback;
}

/** "2 Dec 2026, 10:12 AM" */
export function formatDateTime(value?: string | null, fallback = "—") {
  const parsed = parse(value);
  return parsed ? `${parsed.date}, ${parsed.time}` : (value || fallback);
}

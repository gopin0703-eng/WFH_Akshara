/**
 * Converts UTC ISO timestamps from the backend into the user's local system time.
 */
export function formatLocalDateTime(iso?: string | null, includeSeconds = true): string {
  if (!iso) return '—';
  const trimmed = iso.trim();
  // Ensure timestamps without explicit offset are parsed as UTC
  const hasOffset = /([Zz]|[+-]\d{2}:?\d{2})$/.test(trimmed);
  const normalized = hasOffset ? trimmed : `${trimmed.replace(' ', 'T')}Z`;
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) {
    return trimmed.slice(0, 19).replace('T', ' ');
  }
  const pad = (n: number) => String(n).padStart(2, '0');
  const datePart = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const timePart = includeSeconds
    ? `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
    : `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return `${datePart} ${timePart}`;
}

export function formatNotificationMessage(message: string): string {
  // Replace "YYYY-MM-DD HH:MM:SS UTC" or "YYYY-MM-DDTHH:MM" embedded in backend messages
  return message
    .replace(/(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s*UTC/g, (_, ts) => formatLocalDateTime(ts, true))
    .replace(/(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)/g, (ts) =>
      formatLocalDateTime(ts, false)
    );
}

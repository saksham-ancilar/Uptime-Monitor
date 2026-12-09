// Formatting helpers. The API speaks UTC; everything here renders local time.

const dateTime = new Intl.DateTimeFormat(undefined, {
  year: "numeric",
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

const timeOnly = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" });
const dayAndTime = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const dayOnly = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });

export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso));
}

/** Axis tick: time of day when the axis spans up to a day, otherwise the date. */
export function formatAxisTime(timestamp: number, spanMs: number): string {
  const date = new Date(timestamp);
  if (spanMs <= 24 * 3_600_000) return timeOnly.format(date);
  if (spanMs <= 3 * 24 * 3_600_000) return dayAndTime.format(date);
  return dayOnly.format(date);
}

export function formatTooltipTime(timestamp: number): string {
  return dayAndTime.format(new Date(timestamp));
}

/** 45s · 3m 12s · 2h 5m · 1d 4h */
export function formatDuration(totalSeconds: number): string {
  const seconds = Math.max(0, Math.round(totalSeconds));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ${minutes % 60}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}

/** "12 seconds ago", "3 minutes ago" … */
export function formatRelative(iso: string, now: number = Date.now()): string {
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 5) return "just now";
  if (seconds < 60) return `${seconds} seconds ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return minutes === 1 ? "1 minute ago" : `${minutes} minutes ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return hours === 1 ? "1 hour ago" : `${hours} hours ago`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "1 day ago" : `${days} days ago`;
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms >= 10_000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.round(ms).toLocaleString()} ms`;
}

export function formatUptime(percent: number | null | undefined): string {
  if (percent === null || percent === undefined) return "—";
  // Never round an imperfect record up to a perfect one.
  if (percent < 100 && percent > 99.99) return "99.99%";
  return `${percent.toFixed(Number.isInteger(percent) ? 0 : 2)}%`;
}

export function formatInterval(seconds: number): string {
  if (seconds < 60) return `${seconds} seconds`;
  const minutes = seconds / 60;
  return minutes === 1 ? "1 minute" : `${minutes} minutes`;
}

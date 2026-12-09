import type { RecentCheck } from "../api";
import { formatDateTime, formatMs } from "../format";

const SLOTS = 30;

/** The last 30 checks as thin bars, oldest on the left. */
export function CheckStrip({ checks }: { checks: RecentCheck[] }) {
  const shown = checks.slice(-SLOTS);
  const failed = shown.filter((check) => !check.is_up).length;
  const summary =
    shown.length === 0
      ? "No checks yet"
      : `Last ${shown.length} checks: ${shown.length - failed} succeeded, ${failed} failed`;
  const placeholders = SLOTS - shown.length;

  return (
    <div className="check-strip" role="img" aria-label={summary}>
      {Array.from({ length: placeholders }, (_, index) => (
        <span key={`empty-${index}`} />
      ))}
      {shown.map((check) => (
        <span
          key={check.checked_at}
          className={check.is_up ? "up" : "down"}
          title={`${formatDateTime(check.checked_at)} — ${
            check.is_up ? `Up, ${formatMs(check.response_time_ms)}` : "Failed"
          }`}
        />
      ))}
    </div>
  );
}

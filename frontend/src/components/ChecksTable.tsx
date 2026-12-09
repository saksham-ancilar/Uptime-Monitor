import type { Check } from "../api";
import { formatDateTime, formatMs } from "../format";
import { StatusIcon } from "./StatusBadge";

/** The individual checks behind the chart, newest first. */
export function ChecksTable({ checks }: { checks: Check[] }) {
  if (checks.length === 0) return <p className="muted">No checks yet.</p>;

  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Result</th>
            <th>Time</th>
            <th className="numeric">Response time</th>
            <th className="numeric">HTTP status</th>
            <th>Error</th>
          </tr>
        </thead>
        <tbody>
          {checks.map((check) => (
            <tr key={check.id}>
              <td>
                <span className="inline-status">
                  <StatusIcon name={check.is_up ? "up" : "down"} tone={check.is_up ? "good" : "critical"} />
                  {check.is_up ? "Up" : "Failed"}
                </span>
              </td>
              <td className="nowrap numeric" style={{ textAlign: "left" }}>
                {formatDateTime(check.checked_at)}
              </td>
              <td className="numeric nowrap">{formatMs(check.response_time_ms)}</td>
              <td className="numeric">{check.status_code ?? "—"}</td>
              <td>{check.error ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

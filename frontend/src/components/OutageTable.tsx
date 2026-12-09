import type { Outage } from "../api";
import { formatDateTime, formatDuration } from "../format";
import { StatusIcon } from "./StatusBadge";

export function OutageTable({ outages, now }: { outages: Outage[]; now: number }) {
  if (outages.length === 0) {
    return <p className="muted">No outages recorded. This website has not gone down since it was added.</p>;
  }

  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Status</th>
            <th>Started</th>
            <th>Ended</th>
            <th className="numeric">Duration</th>
            <th>Cause</th>
          </tr>
        </thead>
        <tbody>
          {outages.map((outage) => {
            // An ongoing outage keeps growing between refreshes.
            const duration = outage.ongoing
              ? Math.max(outage.duration_seconds, (now - new Date(outage.started_at).getTime()) / 1000)
              : outage.duration_seconds;
            return (
              <tr key={outage.id}>
                <td>
                  {outage.ongoing ? (
                    <span className="inline-status">
                      <StatusIcon name="down" tone="critical" />
                      Ongoing
                    </span>
                  ) : (
                    <span className="inline-status">
                      <StatusIcon name="up" tone="good" />
                      Resolved
                    </span>
                  )}
                </td>
                <td className="nowrap numeric" style={{ textAlign: "left" }}>
                  {formatDateTime(outage.started_at)}
                </td>
                <td className="nowrap numeric" style={{ textAlign: "left" }}>
                  {outage.ended_at ? formatDateTime(outage.ended_at) : <span className="muted">Not yet</span>}
                </td>
                <td className="numeric nowrap">
                  {formatDuration(duration)}
                  {outage.ongoing && <span className="muted"> so far</span>}
                </td>
                <td>{outage.cause ?? <span className="muted">Unknown</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

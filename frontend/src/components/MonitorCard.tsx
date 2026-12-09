import { Link } from "react-router-dom";
import type { Monitor } from "../api";
import { formatDuration, formatMs, formatRelative, formatUptime } from "../format";
import { useMonitorActions } from "../hooks";
import { CheckStrip } from "./CheckStrip";
import { StatusBadge } from "./StatusBadge";

function subtitle(monitor: Monitor, now: number): string {
  if (monitor.paused) return "Checks are paused";
  if (monitor.status === "down" && monitor.down_since) {
    const seconds = (now - new Date(monitor.down_since).getTime()) / 1000;
    return `Down for ${formatDuration(seconds)}${monitor.last_error ? ` — ${monitor.last_error}` : ""}`;
  }
  if (!monitor.last_checked_at) return "Waiting for the first check";
  return `Checked ${formatRelative(monitor.last_checked_at, now)}`;
}

export function MonitorCard({ monitor, now }: { monitor: Monitor; now: number }) {
  const { setPaused, checkNow, remove } = useMonitorActions();

  function confirmDelete() {
    if (window.confirm(`Stop monitoring ${monitor.name} and delete its history?`)) {
      remove.mutate(monitor.id);
    }
  }

  return (
    <article className="card monitor-card">
      <div style={{ minWidth: 0 }}>
        <div className="monitor-title">
          <StatusBadge monitor={monitor} />
          <Link className="monitor-name" to={`/monitors/${monitor.id}`} title={monitor.name}>
            {monitor.name}
          </Link>
        </div>
        <div className="monitor-url muted small" title={monitor.url}>
          {monitor.url}
        </div>
        <div className="muted small" style={{ marginTop: 3 }}>
          {subtitle(monitor, now)}
        </div>
      </div>

      <div className="check-strip-cell">
        <CheckStrip checks={monitor.recent_checks} />
      </div>

      <div>
        <div className="metric-label">Uptime, 24h</div>
        <div className="metric-value">{formatUptime(monitor.uptime.last_24h)}</div>
      </div>

      <div>
        <div className="metric-label">Response</div>
        <div className="metric-value">{formatMs(monitor.last_response_time_ms)}</div>
      </div>

      <div className="actions">
        <button
          className="button small"
          onClick={() => checkNow.mutate(monitor.id)}
          disabled={monitor.paused || checkNow.isPending}
        >
          Check now
        </button>
        <button
          className="button small"
          onClick={() => setPaused.mutate({ id: monitor.id, paused: !monitor.paused })}
          disabled={setPaused.isPending}
        >
          {monitor.paused ? "Resume" : "Pause"}
        </button>
        <button className="button small danger" onClick={confirmDelete} disabled={remove.isPending}>
          Delete
        </button>
      </div>
    </article>
  );
}

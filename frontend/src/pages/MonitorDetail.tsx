import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { ChecksTable } from "../components/ChecksTable";
import { OutageTable } from "../components/OutageTable";
import { ResponseTimeChart } from "../components/ResponseTimeChart";
import { StatusBadge, StatusIcon } from "../components/StatusBadge";
import {
  formatDateTime,
  formatDuration,
  formatInterval,
  formatMs,
  formatRelative,
  formatUptime,
} from "../format";
import { REFRESH_MS, useMonitorActions, useNow } from "../hooks";

const RANGES = [
  { hours: 1, label: "1 hour" },
  { hours: 24, label: "24 hours" },
  { hours: 24 * 7, label: "7 days" },
  { hours: 24 * 30, label: "30 days" },
];

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="card stat">
      <div className="metric-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="muted small">{hint}</div>}
    </div>
  );
}

export function MonitorDetail() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const now = useNow();
  const [rangeHours, setRangeHours] = useState(24);
  const { setPaused, checkNow, remove } = useMonitorActions();

  const monitorQuery = useQuery({
    queryKey: ["monitors", id],
    queryFn: () => api.getMonitor(id),
    refetchInterval: REFRESH_MS,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 1,
  });
  const found = monitorQuery.isSuccess;

  const responseTimes = useQuery({
    queryKey: ["monitors", id, "response-times", rangeHours],
    queryFn: () => api.listResponseTimes(id, rangeHours),
    refetchInterval: REFRESH_MS,
    // Changing the range keeps the old chart on screen until the new one loads.
    placeholderData: keepPreviousData,
    enabled: found,
  });
  const outages = useQuery({
    queryKey: ["monitors", id, "outages"],
    queryFn: () => api.listOutages(id),
    refetchInterval: REFRESH_MS,
    enabled: found,
  });
  const checks = useQuery({
    queryKey: ["monitors", id, "checks"],
    queryFn: () => api.listChecks(id, 25),
    refetchInterval: REFRESH_MS,
    enabled: found,
  });

  if (monitorQuery.isPending) return <p className="muted">Loading…</p>;

  if (monitorQuery.isError) {
    const missing = monitorQuery.error instanceof ApiError && monitorQuery.error.status === 404;
    return (
      <div className="card empty">
        <h1 className="card-title">{missing ? "Website not found" : "Could not load this website"}</h1>
        <p className="muted" style={{ marginTop: 6 }}>
          {missing ? "It may have been deleted." : monitorQuery.error.message}{" "}
          <Link to="/">Back to all websites</Link>
        </p>
      </div>
    );
  }

  const monitor = monitorQuery.data;

  function confirmDelete() {
    if (window.confirm(`Stop monitoring ${monitor.name} and delete its history?`)) {
      remove.mutate(monitor.id, { onSuccess: () => navigate("/") });
    }
  }

  const points = responseTimes.data ?? [];
  const totalChecks = points.reduce((sum, point) => sum + point.checks, 0);
  const succeeded = points.reduce((sum, point) => sum + point.checks - point.failed, 0);
  const weightedMs = points.reduce(
    (sum, point) => sum + (point.avg_response_time_ms ?? 0) * (point.checks - point.failed),
    0,
  );
  const averageMs = succeeded > 0 ? weightedMs / succeeded : null;
  const rangeLabel = RANGES.find((range) => range.hours === rangeHours)!.label;

  return (
    <>
      <p className="small">
        <Link to="/">← All websites</Link>
      </p>

      <header className="detail-header">
        <div style={{ minWidth: 0 }}>
          <div className="monitor-title" style={{ flexWrap: "wrap" }}>
            <h1 className="detail-name">{monitor.name}</h1>
            <StatusBadge monitor={monitor} />
          </div>
          <p className="muted" style={{ marginTop: 4, overflowWrap: "anywhere" }}>
            <a href={monitor.url} target="_blank" rel="noreferrer noopener">
              {monitor.url}
            </a>
            {" · "}checked every {formatInterval(monitor.interval_seconds)}
            {monitor.last_checked_at && ` · last checked ${formatRelative(monitor.last_checked_at, now)}`}
          </p>
        </div>
        <div className="actions">
          <button
            className="button"
            onClick={() => checkNow.mutate(monitor.id)}
            disabled={monitor.paused || checkNow.isPending}
          >
            Check now
          </button>
          <button
            className="button"
            onClick={() => setPaused.mutate({ id: monitor.id, paused: !monitor.paused })}
            disabled={setPaused.isPending}
          >
            {monitor.paused ? "Resume" : "Pause"}
          </button>
          <button className="button danger" onClick={confirmDelete} disabled={remove.isPending}>
            Delete
          </button>
        </div>
      </header>

      {monitor.status === "down" && !monitor.paused && (
        <div className="alert" role="status">
          <StatusIcon name="down" tone="critical" size={20} />
          <span>
            <strong>Down</strong>
            {monitor.down_since && (
              <>
                {" "}
                since {formatDateTime(monitor.down_since)} (
                {formatDuration((now - new Date(monitor.down_since).getTime()) / 1000)})
              </>
            )}
            {monitor.last_error && <> — {monitor.last_error}</>}
          </span>
        </div>
      )}

      <section className="stat-grid" aria-label="Uptime">
        <Stat label="Uptime, last 24 hours" value={formatUptime(monitor.uptime.last_24h)} />
        <Stat label="Uptime, last 7 days" value={formatUptime(monitor.uptime.last_7d)} />
        <Stat label="Uptime, last 30 days" value={formatUptime(monitor.uptime.last_30d)} />
        <Stat
          label="Latest response time"
          value={formatMs(monitor.last_response_time_ms)}
          hint={monitor.last_status_code ? `HTTP ${monitor.last_status_code}` : undefined}
        />
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Response time</h2>
            <p className="muted small">
              {totalChecks === 0
                ? `No checks in the last ${rangeLabel}`
                : succeeded === 0
                  ? `Last ${rangeLabel}: ${totalChecks.toLocaleString()} ${
                      totalChecks === 1 ? "check" : "checks"
                    }, none succeeded`
                  : `Last ${rangeLabel}: average ${formatMs(averageMs)} over ${totalChecks.toLocaleString()} ${
                      totalChecks === 1 ? "check" : "checks"
                    }, ${(totalChecks - succeeded).toLocaleString()} failed`}
            </p>
          </div>
          <div className="segmented" role="group" aria-label="Time range">
            {RANGES.map((range) => (
              <button
                key={range.hours}
                type="button"
                aria-pressed={range.hours === rangeHours}
                onClick={() => setRangeHours(range.hours)}
              >
                {range.label}
              </button>
            ))}
          </div>
        </div>
        {responseTimes.isError ? (
          <p className="muted">Could not load response times: {responseTimes.error.message}</p>
        ) : (
          <ResponseTimeChart
            points={points}
            rangeHours={rangeHours}
            now={now}
            loading={responseTimes.isPlaceholderData}
          />
        )}
      </section>

      <section className="card">
        <div className="card-header">
          <h2 className="card-title">Outages</h2>
          {outages.data && outages.data.length > 0 && (
            <span className="muted small">
              {outages.data.length} recorded
            </span>
          )}
        </div>
        {outages.isError ? (
          <p className="muted">Could not load outages: {outages.error.message}</p>
        ) : (
          <OutageTable outages={outages.data ?? []} now={now} />
        )}
      </section>

      <section className="card">
        <div className="card-header">
          <h2 className="card-title">Recent checks</h2>
          <span className="muted small">Latest 25</span>
        </div>
        {checks.isError ? (
          <p className="muted">Could not load checks: {checks.error.message}</p>
        ) : (
          <ChecksTable checks={checks.data ?? []} />
        )}
      </section>
    </>
  );
}

import { useQuery } from "@tanstack/react-query";
import { api, type Monitor } from "../api";
import { AddMonitorForm } from "../components/AddMonitorForm";
import { MonitorCard } from "../components/MonitorCard";
import { type IconName, StatusIcon, type Tone } from "../components/StatusBadge";
import { REFRESH_MS, useNow } from "../hooks";

function overall(monitors: Monitor[]): { icon: IconName; tone: Tone; title: string } {
  const active = monitors.filter((monitor) => !monitor.paused);
  const down = active.filter((monitor) => monitor.status === "down").length;
  const pending = active.filter((monitor) => monitor.status === "pending").length;

  if (down > 0) {
    const title = down === 1 ? "1 website is down" : `${down} websites are down`;
    return { icon: "down", tone: "critical", title };
  }
  if (active.length === 0) return { icon: "paused", tone: "neutral", title: "All checks are paused" };
  if (pending === active.length) return { icon: "pending", tone: "neutral", title: "Running the first checks" };
  return { icon: "up", tone: "good", title: "All websites are up" };
}

function Banner({ monitors }: { monitors: Monitor[] }) {
  const { icon, tone, title } = overall(monitors);
  const up = monitors.filter((monitor) => !monitor.paused && monitor.status === "up").length;
  const down = monitors.filter((monitor) => !monitor.paused && monitor.status === "down").length;
  const paused = monitors.filter((monitor) => monitor.paused).length;
  const parts = [
    `${monitors.length} ${monitors.length === 1 ? "website" : "websites"}`,
    `${up} up`,
    `${down} down`,
    ...(paused ? [`${paused} paused`] : []),
  ];

  return (
    <section className="card banner" aria-live="polite">
      <StatusIcon name={icon} tone={tone} size={32} />
      <div>
        <h1 className="banner-title">{title}</h1>
        <p className="muted small">{parts.join(" · ")}</p>
      </div>
    </section>
  );
}

export function Dashboard() {
  const now = useNow();
  const { data: monitors, error, isPending } = useQuery({
    queryKey: ["monitors"],
    queryFn: api.listMonitors,
    refetchInterval: REFRESH_MS,
  });

  return (
    <>
      {monitors && monitors.length > 0 && <Banner monitors={monitors} />}

      <AddMonitorForm />

      {error && (
        <div className="alert" role="alert">
          <StatusIcon name="down" tone="critical" />
          <span>Could not load websites: {error.message}</span>
        </div>
      )}

      {isPending && <p className="muted">Loading…</p>}

      {monitors && monitors.length === 0 && (
        <div className="card empty">
          <h2 className="card-title">No websites yet</h2>
          <p className="muted" style={{ marginTop: 6 }}>
            Add a URL above. It is checked straight away and then on the interval you choose.
          </p>
        </div>
      )}

      {monitors && monitors.length > 0 && (
        <section className="monitor-list" aria-label="Monitored websites">
          {monitors.map((monitor) => (
            <MonitorCard key={monitor.id} monitor={monitor} now={now} />
          ))}
        </section>
      )}
    </>
  );
}

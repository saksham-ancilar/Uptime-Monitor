import type { Monitor } from "../api";

export type Tone = "good" | "critical" | "neutral";
export type IconName = "up" | "down" | "pending" | "paused";

const PATHS: Record<IconName, JSX.Element> = {
  // Filled circle with a check mark.
  up: (
    <path
      fillRule="evenodd"
      d="M8 16A8 8 0 1 0 8 0a8 8 0 0 0 0 16Zm3.7-9.3a1 1 0 0 0-1.4-1.4L7 8.6 5.7 7.3a1 1 0 0 0-1.4 1.4l2 2a1 1 0 0 0 1.4 0l4-4Z"
    />
  ),
  // Filled circle with a cross.
  down: (
    <path
      fillRule="evenodd"
      d="M8 16A8 8 0 1 0 8 0a8 8 0 0 0 0 16ZM5.7 4.3a1 1 0 0 0-1.4 1.4L6.6 8l-2.3 2.3a1 1 0 1 0 1.4 1.4L8 9.4l2.3 2.3a1 1 0 0 0 1.4-1.4L9.4 8l2.3-2.3a1 1 0 0 0-1.4-1.4L8 6.6 5.7 4.3Z"
    />
  ),
  // Filled circle with clock hands.
  pending: (
    <path
      fillRule="evenodd"
      d="M8 16A8 8 0 1 0 8 0a8 8 0 0 0 0 16Zm1-11.5a1 1 0 1 0-2 0V8c0 .3.1.5.3.7l2.2 2.2a1 1 0 0 0 1.4-1.4L9 7.6V4.5Z"
    />
  ),
  // Filled circle with pause bars.
  paused: (
    <path
      fillRule="evenodd"
      d="M8 16A8 8 0 1 0 8 0a8 8 0 0 0 0 16ZM6.5 5a1 1 0 0 0-1 1v4a1 1 0 1 0 2 0V6a1 1 0 0 0-1-1Zm3 0a1 1 0 0 0-1 1v4a1 1 0 1 0 2 0V6a1 1 0 0 0-1-1Z"
    />
  ),
};

export function StatusIcon({ name, tone, size = 16 }: { name: IconName; tone: Tone; size?: number }) {
  return (
    <svg
      className={`icon ${tone}`}
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="currentColor"
      aria-hidden="true"
    >
      {PATHS[name]}
    </svg>
  );
}

/** How a monitor's state is shown everywhere: one icon, one tone, one word. */
export function describeStatus(monitor: Pick<Monitor, "status" | "paused">): {
  icon: IconName;
  tone: Tone;
  label: string;
} {
  if (monitor.paused) return { icon: "paused", tone: "neutral", label: "Paused" };
  if (monitor.status === "up") return { icon: "up", tone: "good", label: "Up" };
  if (monitor.status === "down") return { icon: "down", tone: "critical", label: "Down" };
  return { icon: "pending", tone: "neutral", label: "Checking" };
}

export function StatusBadge({ monitor }: { monitor: Pick<Monitor, "status" | "paused"> }) {
  const { icon, tone, label } = describeStatus(monitor);
  const variant = monitor.paused ? "paused" : monitor.status;
  return (
    <span className={`status-badge ${variant}`}>
      <StatusIcon name={icon} tone={tone} />
      {label}
    </span>
  );
}

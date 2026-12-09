import {
  Area,
  CartesianGrid,
  ComposedChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ResponseTimePoint } from "../api";
import { formatAxisTime, formatMs, formatTooltipTime } from "../format";
import { StatusIcon } from "./StatusBadge";

interface ChartPoint {
  time: number;
  avg: number | null;
  max: number | null;
  checks: number;
  failed: number;
}

const MIN_SPAN_MS = 5 * 60_000;
const MAX_TICKS = 7;

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const TICK_STEPS = [
  MINUTE, 2 * MINUTE, 5 * MINUTE, 10 * MINUTE, 15 * MINUTE, 30 * MINUTE,
  HOUR, 2 * HOUR, 3 * HOUR, 6 * HOUR, 12 * HOUR,
  DAY, 2 * DAY, 5 * DAY, 7 * DAY,
];

/** Axis ticks on round local times (16:10, 16:15 … or midnight for long spans). */
function timeTicks(start: number, end: number): number[] {
  const span = end - start;
  const step = TICK_STEPS.find((candidate) => span / candidate <= MAX_TICKS) ?? 7 * DAY;
  // Shift into local time so that hour and day steps land on local hours and midnight.
  const offset = new Date(start).getTimezoneOffset() * MINUTE;
  const ticks: number[] = [];
  for (let tick = Math.ceil((start - offset) / step) * step + offset; tick <= end; tick += step) {
    ticks.push(tick);
  }
  return ticks;
}

interface Band {
  from: number;
  to: number;
}

/** Width of one bucket, taken from the spacing of the data. */
function bucketWidth(points: ChartPoint[]): number {
  let width = Infinity;
  for (let i = 1; i < points.length; i++) {
    width = Math.min(width, points[i].time - points[i - 1].time);
  }
  return Number.isFinite(width) ? width : 60_000;
}

/** Merge neighbouring buckets that contain failed checks into shaded bands. */
function failureBands(points: ChartPoint[], width: number): Band[] {
  const bands: Band[] = [];
  for (const point of points) {
    if (point.failed === 0) continue;
    const last = bands[bands.length - 1];
    if (last && point.time <= last.to + 1) last.to = point.time + width;
    else bands.push({ from: point.time, to: point.time + width });
  }
  return bands;
}

function ChartTooltip({ active, payload }: { active?: boolean; payload?: { payload: ChartPoint }[] }) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="tooltip">
      <div className="muted">{formatTooltipTime(point.time)}</div>
      {point.avg !== null ? (
        <>
          <div className="tooltip-row">
            <span className="legend-line" />
            <span className="tooltip-value">{formatMs(point.avg)}</span>
            <span className="muted">average</span>
          </div>
          {point.checks > 1 && point.max !== null && (
            <div className="tooltip-row muted">Slowest {formatMs(point.max)}</div>
          )}
        </>
      ) : (
        <div className="tooltip-row">
          <span className="tooltip-value">No response</span>
        </div>
      )}
      {point.failed > 0 && (
        <div className="tooltip-row">
          <StatusIcon name="down" tone="critical" size={14} />
          <span>
            {point.failed} of {point.checks} {point.checks === 1 ? "check" : "checks"} failed
          </span>
        </div>
      )}
    </div>
  );
}

export function ResponseTimeChart({
  points,
  rangeHours,
  now,
  loading,
}: {
  points: ResponseTimePoint[];
  rangeHours: number;
  now: number;
  loading: boolean;
}) {
  const data: ChartPoint[] = points.map((point) => ({
    time: new Date(point.bucket_start).getTime(),
    avg: point.avg_response_time_ms,
    max: point.max_response_time_ms,
    checks: point.checks,
    failed: point.failed,
  }));

  if (data.length === 0) {
    return (
      <div className="chart-empty muted">
        <p>No checks in this period yet.</p>
      </div>
    );
  }

  const width = bucketWidth(data);
  const bands = failureBands(data, width);
  // The axis covers the chosen range, but never starts before the first
  // check: a site added ten minutes ago fills the chart instead of a sliver
  // at its right edge. It always spans at least a few minutes.
  const end = Math.max(now, data[data.length - 1].time + width);
  // One bucket of padding keeps the first point clear of the axis.
  const firstShown = data[0].time - width;
  const start = Math.min(Math.max(now - rangeHours * HOUR, firstShown), end - MIN_SPAN_MS);
  const domain: [number, number] = [start, end];
  const span = end - start;
  const ticks = timeTicks(start, end);
  const hasFailures = bands.length > 0;

  return (
    <>
      <div className={`chart${loading ? " loading" : ""}`}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: 24, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis
              dataKey="time"
              type="number"
              scale="time"
              domain={domain}
              allowDataOverflow
              ticks={ticks}
              interval={0}
              tickFormatter={(value: number) => formatAxisTime(value, span)}
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
              tickLine={false}
              axisLine={{ stroke: "var(--axis)" }}
              minTickGap={48}
            />
            <YAxis
              width={64}
              tickFormatter={(value: number) => `${value.toLocaleString()} ms`}
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
              tickLine={false}
              axisLine={false}
              domain={[0, "auto"]}
              allowDecimals={false}
            />
            {bands.map((band) => (
              <ReferenceArea
                key={band.from}
                x1={Math.max(band.from, domain[0])}
                x2={Math.min(band.to, domain[1])}
                fill="var(--status-critical)"
                fillOpacity={0.14}
                stroke="none"
                ifOverflow="hidden"
              />
            ))}
            <Tooltip
              content={<ChartTooltip />}
              cursor={{ stroke: "var(--axis)", strokeWidth: 1 }}
              isAnimationActive={false}
            />
            <Area
              type="linear"
              dataKey="avg"
              stroke="var(--series-1)"
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              fill="var(--series-1)"
              fillOpacity={0.1}
              connectNulls={false}
              // A lone point between gaps has no line segment, so draw dots
              // whenever the series is sparse enough for them to stay legible.
              dot={data.length <= 40 ? { r: 3, fill: "var(--series-1)", stroke: "var(--surface)", strokeWidth: 1.5 } : false}
              activeDot={{ r: 4.5, fill: "var(--series-1)", stroke: "var(--surface)", strokeWidth: 2 }}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="legend">
        <span className="legend-item">
          <span className="legend-line" />
          Average response time
        </span>
        {hasFailures && (
          <span className="legend-item">
            <span className="legend-band" />
            Period with failed checks
          </span>
        )}
      </div>
    </>
  );
}

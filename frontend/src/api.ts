// The only module that talks to the backend.

export type Status = "pending" | "up" | "down";

export interface RecentCheck {
  checked_at: string;
  is_up: boolean;
  response_time_ms: number | null;
}

export interface Uptime {
  last_24h: number | null;
  last_7d: number | null;
  last_30d: number | null;
}

export interface Monitor {
  id: number;
  name: string;
  url: string;
  interval_seconds: number;
  paused: boolean;
  status: Status;
  last_checked_at: string | null;
  last_response_time_ms: number | null;
  last_status_code: number | null;
  last_error: string | null;
  created_at: string;
  down_since: string | null;
  uptime: Uptime;
  recent_checks: RecentCheck[];
}

export interface Check {
  id: number;
  checked_at: string;
  is_up: boolean;
  status_code: number | null;
  response_time_ms: number | null;
  error: string | null;
}

export interface ResponseTimePoint {
  bucket_start: string;
  avg_response_time_ms: number | null;
  max_response_time_ms: number | null;
  checks: number;
  failed: number;
}

export interface Outage {
  id: number;
  started_at: string;
  ended_at: string | null;
  duration_seconds: number;
  ongoing: boolean;
  cause: string | null;
}

export interface NewMonitor {
  url: string;
  name?: string;
  interval_seconds: number;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Turn a FastAPI error body into one readable sentence. */
function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string; loc?: unknown[] };
    const field = Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1]) : "";
    const message = (first.msg ?? "Invalid value").replace(/^Value error, /, "");
    return field && field !== "body" ? `${field}: ${message}` : message;
  }
  return `Request failed (${status})`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError("Cannot reach the server. Is the API running?", 0);
  }
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(errorMessage(body, response.status), response.status);
  return body as T;
}

export const api = {
  listMonitors: () => request<Monitor[]>("/monitors"),
  getMonitor: (id: number) => request<Monitor>(`/monitors/${id}`),
  createMonitor: (monitor: NewMonitor) =>
    request<Monitor>("/monitors", { method: "POST", body: JSON.stringify(monitor) }),
  updateMonitor: (id: number, changes: Partial<Pick<Monitor, "name" | "paused" | "interval_seconds">>) =>
    request<Monitor>(`/monitors/${id}`, { method: "PATCH", body: JSON.stringify(changes) }),
  deleteMonitor: (id: number) => request<void>(`/monitors/${id}`, { method: "DELETE" }),
  checkNow: (id: number) => request<Monitor>(`/monitors/${id}/check-now`, { method: "POST" }),
  listChecks: (id: number, limit = 50) => request<Check[]>(`/monitors/${id}/checks?limit=${limit}`),
  listResponseTimes: (id: number, hours: number) =>
    request<ResponseTimePoint[]>(`/monitors/${id}/response-times?hours=${hours}`),
  listOutages: (id: number) => request<Outage[]>(`/monitors/${id}/outages`),
};

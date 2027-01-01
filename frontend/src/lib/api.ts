/** The only file that talks HTTP. The access token lives in memory, never in storage. */

export interface User {
  id: string;
  email: string;
  full_name: string;
  email_verified_at: string | null;
  chat: string | null;
  status_slug: string | null;
  status_title: string | null;
}
export interface Session {
  access_token: string;
  user: User;
}
export type State = "pending" | "up" | "slow" | "down" | "paused";
export interface MonitorInput {
  name: string;
  url: string;
  method: "GET" | "HEAD";
  expected_status: number;
  keyword: string | null;
  interval_seconds: number;
  timeout_seconds: number;
  slow_ms: number | null;
  failure_threshold: number;
  recovery_threshold: number;
  email_alerts: boolean;
  chat_alerts: boolean;
  on_status_page: boolean;
}
export interface Monitor extends MonitorInput {
  id: string;
  enabled: boolean;
  state: State;
  last_checked_at: string | null;
  active_incident_id: string | null;
}
export interface Bucket {
  at: string;
  checks: number;
  failed: number;
  slow: number;
  median_ms: number | null;
  p95_ms: number | null;
}
export interface MonitorSummary extends Monitor {
  uptime_24h: number | null;
  median_ms_24h: number | null;
  strip: Bucket[];
}
export interface Check {
  checked_at: string;
  ok: boolean;
  slow: boolean;
  status_code: number | null;
  response_ms: number | null;
  error: string | null;
}
export type Window = "24h" | "7d" | "30d" | "90d";
export interface Stats {
  checks: number;
  failed: number;
  uptime: number | null;
  median_ms: number | null;
  p95_ms: number | null;
  incidents: number;
  downtime_seconds: number;
  mean_recovery_seconds: number | null;
  series: Bucket[];
}
export interface Incident {
  id: string;
  monitor_id: string;
  monitor_name: string;
  kind: "down" | "slow";
  cause: string;
  status: "open" | "acknowledged" | "resolved";
  started_at: string;
  detected_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
}
export interface IncidentDetail extends Incident {
  events: { at: string; kind: string; text: string }[];
}
export interface Day {
  at: string;
  checks: number;
  failed: number;
}
export interface PublicStatus {
  title: string;
  checking: boolean;
  services: { name: string; state: State; uptime: number | null; days: Day[] }[];
  incidents: {
    service: string;
    kind: "down" | "slow";
    being_handled: boolean;
    started_at: string;
    resolved_at: string | null;
  }[];
}
export interface Health {
  worker: "ok" | "stopped";
  email: boolean;
  registration_open: boolean;
  min_interval_seconds: number;
}

const MESSAGES: Record<string, string> = {
  interval_too_short: "This server does not allow such a short interval.",
  timeout_too_long: "The time limit must not be longer than the interval.",
  too_many_monitors: "You have reached the limit of services. Delete one first.",
  already_resolved: "This incident is already resolved.",
  link_invalid: "This link is not valid or has expired. Ask for a new one under Account.",
  chat_address_invalid: "Use a webhook address from Slack or Discord.",
  chat_failed: "No message could be delivered to this address. Copy it again and retry.",
  status_address_taken: "This address is already used. Choose another one.",
  "Status page not found": "There is no status page at this address.",
  registration_closed: "New accounts are closed on this server.",
  "Email already registered": "This email already has an account. Sign in instead.",
  "Invalid email or password": "The email or password is wrong.",
  "Current password is incorrect": "The current password is wrong.",
  "Too many attempts": "Too many attempts. Wait a minute, then try again.",
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export const messageOf = (error: unknown) =>
  error instanceof ApiError ? error.message : "Something went wrong. Try again.";

let accessToken: string | null = null;
let refreshing: Promise<Session | null> | null = null;
let onSessionLost: () => void = () => {};

export const setAccessToken = (token: string | null) => void (accessToken = token);
export const setSessionLostHandler = (handler: () => void) => void (onSessionLost = handler);

function send(path: string, method = "GET", body?: unknown) {
  const headers: Record<string, string> = {};
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  return fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: "include",
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new ApiError(0, "The PulseOps server cannot be reached. Check your connection.");
  });
}

/**
 * Refresh tokens work once, so two simultaneous refreshes would look like theft.
 * `refreshing` shares one request inside a tab; the Web Lock queues other tabs.
 */
export function refreshSession(): Promise<Session | null> {
  const run = async () => {
    const response = await send("/auth/refresh", "POST");
    if (!response.ok) return null;
    const session: Session = await response.json();
    accessToken = session.access_token;
    return session;
  };
  refreshing ??= (
    navigator.locks ? navigator.locks.request("pulseops-refresh", run) : run()
  ).finally(() => (refreshing = null)) as Promise<Session | null>;
  return refreshing;
}

async function request(path: string, method: string, body?: unknown): Promise<Response> {
  let response = await send(path, method, body);
  if (response.status === 401 && !path.startsWith("/auth/")) {
    if (await refreshSession()) response = await send(path, method, body);
    else onSessionLost();
  }
  if (response.ok) return response;
  const data = await response.json().catch(() => ({}));
  const detail = typeof data.detail === "string" ? data.detail : "";
  const field = data.errors?.[0];
  throw new ApiError(
    response.status,
    field
      ? `${String(field.field).replaceAll("_", " ")}: ${field.message}`
      : (MESSAGES[detail] ?? "Something went wrong on the server. Try again."),
  );
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await request(path, method, body);
  return response.status === 204 ? (undefined as T) : response.json();
}

/** Fetches a file with the session token, then hands it to the browser to save. */
export async function download(path: string, filename: string) {
  const blob = await (await request(path, "GET")).blob();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

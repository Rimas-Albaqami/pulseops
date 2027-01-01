import type { Check, State } from "./api";

export function percent(value: number | null) {
  if (value === null) return "–";
  // Rounded down, so 99.996% never reads as a perfect 100%.
  return `${(Math.floor(value * 10_000) / 100).toFixed(2).replace(/\.?0+$/, "")}%`;
}

export const ms = (value: number | null) =>
  value === null ? "–" : `${value.toLocaleString("en")} ms`;

export function duration(seconds: number) {
  const s = Math.max(Math.round(seconds), 0);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  const [h, m] = [Math.floor(s / 3600), Math.floor((s % 3600) / 60)];
  return h < 48 ? `${h} h ${m} min` : `${Math.floor(h / 24)} days`;
}

export const since = (start: string, end?: string | null) =>
  duration(((end ? Date.parse(end) : Date.now()) - Date.parse(start)) / 1000);

export const moment = (iso: string) =>
  new Date(iso).toLocaleString("en", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  });

export const interval = (s: number) =>
  s < 60 ? `${s} seconds` : s === 60 ? "minute" : s < 3600 ? `${s / 60} minutes` : "hour";

export const STATE: Record<State, { label: string; color: string }> = {
  up: { label: "Up", color: "var(--up)" },
  slow: { label: "Slow", color: "var(--slow)" },
  down: { label: "Down", color: "var(--down)" },
  pending: { label: "Waiting for first check", color: "var(--soft)" },
  paused: { label: "Paused", color: "var(--soft)" },
};

const ERRORS: Record<string, string> = {
  timeout: "No answer in time",
  dns: "Host name not found",
  connection: "Connection failed",
  tls: "HTTPS certificate not valid",
  private_address: "Private addresses cannot be monitored",
  status: "Unexpected status code",
  keyword: "Expected text missing",
  protocol: "Answer was not valid HTTP",
};

export const outcome = (check: Check) =>
  check.error ? (ERRORS[check.error] ?? "Failed") : check.slow ? "Slow" : "Healthy";

import { useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { Alert, Button, Checkbox, Field, Loading, Notice, Select, Title } from "@/components/ui";
import { api, messageOf, type Check, type Health, type Monitor, type MonitorInput } from "@/lib/api";
import { interval, ms, outcome } from "@/lib/format";
import { useLive } from "@/lib/useLive";

const EMPTY: MonitorInput = {
  name: "",
  url: "https://",
  method: "GET",
  expected_status: 200,
  keyword: null,
  interval_seconds: 60,
  timeout_seconds: 10,
  slow_ms: null,
  failure_threshold: 2,
  recovery_threshold: 2,
  email_alerts: true,
  chat_alerts: true,
  on_status_page: false,
};
const INTERVALS = [5, 10, 30, 60, 300, 600, 900, 3600];

function read(form: HTMLFormElement): MonitorInput {
  const data = new FormData(form);
  const text = (key: string) => String(data.get(key) ?? "").trim();
  return {
    name: text("name"),
    url: text("url"),
    method: text("method") as "GET",
    expected_status: Number(text("expected_status")),
    keyword: text("keyword") || null,
    interval_seconds: Number(text("interval_seconds")),
    timeout_seconds: Number(text("timeout_seconds")),
    slow_ms: text("slow_ms") ? Number(text("slow_ms")) : null,
    failure_threshold: Number(text("failure_threshold")),
    recovery_threshold: Number(text("recovery_threshold")),
    email_alerts: data.has("email_alerts"),
    chat_alerts: data.has("chat_alerts"),
    on_status_page: data.has("on_status_page"),
  };
}

function Form({ initial, id }: { initial: MonitorInput; id?: string }) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [trial, setTrial] = useState<Check | null>(null);
  const [busy, setBusy] = useState(false);
  const [every, setEvery] = useState(initial.interval_seconds);
    const [limit, setLimit] = useState(String(initial.timeout_seconds));
  const { data: health } = useLive<Health>("/health", 600);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setTrial(null);
    try {
      await action();
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  const save = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const body = read(event.currentTarget);
    run(async () => {
      const saved = await api<Monitor>(id ? `/monitors/${id}` : "/monitors", id ? "PUT" : "POST", body);
      navigate(`/services/${saved.id}`);
    });
  };
  const test = (form: HTMLFormElement) => {
    if (!form.reportValidity()) return;
    const { url, method, expected_status, keyword, timeout_seconds, slow_ms } = read(form);
    const body = { url, method, expected_status, keyword, timeout_seconds, slow_ms };
    run(async () => setTrial(await api<Check>("/monitors/test", "POST", body)));
  };
  const changeEvery = (seconds: number) => {
    setEvery(seconds);
    if (Number(limit) > seconds) setLimit(String(seconds));
  };
  const allowed = INTERVALS.filter((s) => s >= (health?.min_interval_seconds ?? 30));
  const intervals = [...new Set([...allowed, every])].sort((a, b) => a - b);

  return (
    <form onSubmit={save} className="max-w-2xl space-y-8">
      <div className="space-y-4">
        <Field label="Name" name="name" defaultValue={initial.name} required maxLength={100} />
        <Field label="Address" name="url" type="url" defaultValue={initial.url} required maxLength={2000} />
        <Select label="Check every" name="interval_seconds" value={every} onChange={(e) => changeEvery(Number(e.target.value))}>
          {intervals.map((s) => (
            <option key={s} value={s}>
              {interval(s)}
            </option>
          ))}
        </Select>
      </div>
      <fieldset className="space-y-4 border-t border-line pt-6">
        <legend className="float-start mb-4 w-full text-lg font-bold">What counts as healthy</legend>
        <div className="clear-both grid gap-4 sm:grid-cols-2">
          <Select label="Request" name="method" defaultValue={initial.method}>
            <option>GET</option>
            <option>HEAD</option>
          </Select>
          <Field label="Expected status code" name="expected_status" type="number" min={100} max={599} defaultValue={initial.expected_status} required />
          <Field label="Give up after (seconds)" name="timeout_seconds" type="number" min={1} max={30} value={limit} onChange={(e) => setLimit(e.target.value)} required />
          <Field label="Slow above (milliseconds)" name="slow_ms" type="number" min={50} max={30000} defaultValue={initial.slow_ms ?? ""} hint="Leave empty to ignore speed." />
        </div>
        <Field label="Text the answer must contain" name="keyword" maxLength={200} defaultValue={initial.keyword ?? ""} hint="Optional, GET only. Finds errors that still return status 200." />
      </fieldset>
      <fieldset className="space-y-4 border-t border-line pt-6">
        <legend className="float-start mb-4 w-full text-lg font-bold">When to alert</legend>
        <div className="clear-both grid gap-4 sm:grid-cols-2">
          <Field label="Failed checks in a row" name="failure_threshold" type="number" min={1} max={10} defaultValue={initial.failure_threshold} required hint="Higher means fewer false alarms, but later alerts." />
          <Field label="Good checks to recover" name="recovery_threshold" type="number" min={1} max={10} defaultValue={initial.recovery_threshold} required hint="Higher avoids closing too early when a service comes and goes." />
        </div>
        <Checkbox name="email_alerts" defaultChecked={initial.email_alerts}>
          Email me when it fails and when it recovers
        </Checkbox>
        <Checkbox
          name="chat_alerts"
          defaultChecked={initial.chat_alerts}
          hint={user?.chat ? undefined : "Starts after you connect Slack or Discord under Account."}
        >
          Send the same to {user?.chat ?? "Slack or Discord"}
        </Checkbox>
      </fieldset>
      <fieldset className="space-y-4 border-t border-line pt-6">
        <legend className="float-start mb-4 w-full text-lg font-bold">Who can see it</legend>
        <div className="clear-both">
          <Checkbox
            name="on_status_page"
            defaultChecked={initial.on_status_page}
            hint={`Everyone with the link sees the name, state and uptime, never the address.${user?.status_slug ? "" : " Create the page under Account."}`}
          >
            Show on my public status page
          </Checkbox>
        </div>
      </fieldset>
      {error && <Alert>{error}</Alert>}
      {trial && (
        <Notice>
          <p role="status">
            <strong>{outcome(trial)}</strong>
            {trial.status_code && `, status ${trial.status_code}`}
            {trial.response_ms !== null && `, ${ms(trial.response_ms)}`}
          </p>
        </Notice>
      )}
      <div className="flex gap-2">
        <Button type="submit" disabled={busy}>
          {id ? "Save changes" : "Add service"}
        </Button>
        <Button quiet disabled={busy} onClick={(e) => test(e.currentTarget.form!)}>
          Test now
        </Button>
      </div>
    </form>
  );
}

export function NewService() {
  return (
    <>
      <Title>Add a service</Title>
      <Form initial={EMPTY} />
    </>
  );
}

export function EditService() {
  const { id } = useParams();
  // Loaded once in practice: an hourly refresh does not disturb typing, fields keep their text.
  const { data, error } = useLive<Monitor>(`/monitors/${id}`, 3600);
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  return (
    <>
      <Title>Edit {data.name}</Title>
      <Form initial={data} id={id} />
    </>
  );
}

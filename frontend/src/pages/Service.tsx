import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { IncidentRows } from "@/components/IncidentRows";
import { Strip } from "@/components/Strip";
import { Alert, Button, ButtonLink, Loading, StateMark, Title } from "@/components/ui";
import { api, messageOf, type Check, type Incident, type Monitor, type Stats, type Window } from "@/lib/api";
import { duration, interval, moment, ms, outcome, percent } from "@/lib/format";
import { useLive } from "@/lib/useLive";
import { cn } from "@/lib/utils";

const WINDOWS: [Window, string][] = [
  ["24h", "24 hours"],
  ["7d", "7 days"],
  ["30d", "30 days"],
  ["90d", "90 days"],
];

function Figures({ stats }: { stats: Stats }) {
  const items = [
    ["Uptime", percent(stats.uptime)],
    ["Typical answer", ms(stats.median_ms)],
    ["Slowest 5% above", ms(stats.p95_ms)],
    ["Time down", duration(stats.downtime_seconds)],
    ["Average time to recover", stats.mean_recovery_seconds === null ? "–" : duration(stats.mean_recovery_seconds)],
  ];
  return (
    <dl className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-3 md:flex md:justify-between">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt className="text-sm text-soft">{label}</dt>
          <dd className="text-2xl font-bold" data-testid={label}>
            {value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Service() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [window_, setWindow] = useState<Window>("24h");
  const [error, setError] = useState<string | null>(null);
  const monitor = useLive<Monitor>(`/monitors/${id}`, 5);
  const stats = useLive<Stats>(`/monitors/${id}/stats?window=${window_}`, 10);
  const checks = useLive<Check[]>(`/monitors/${id}/checks`, 5);
  const incidents = useLive<Incident[]>(`/incidents?monitor_id=${id}&limit=10`, 5);

  const m = monitor.data;
  if (!m) return monitor.error ? <Alert>{monitor.error}</Alert> : <Loading />;

  const act = (action: () => Promise<unknown>) => {
    setError(null);
    action().catch((e) => setError(messageOf(e)));
  };

  return (
    <div className="space-y-10">
      <div>
        <Title
          actions={
            <>
              <Button
                quiet
                onClick={() =>
                  act(async () => {
                    await api(`/monitors/${id}`, "PATCH", { enabled: !m.enabled });
                    monitor.reload();
                    incidents.reload();
                  })
                }
              >
                {m.enabled ? "Pause" : "Resume"}
              </Button>
              <ButtonLink quiet to={`/services/${id}/edit`}>
                Edit
              </ButtonLink>
              <Button
                quiet
                onClick={() =>
                  confirm(`Delete ${m.name} with all its history?`) &&
                  act(async () => {
                    await api(`/monitors/${id}`, "DELETE");
                    navigate("/");
                  })
                }
              >
                Delete
              </Button>
            </>
          }
        >
          {m.name}
        </Title>
        <div className="-mt-4 space-y-1 text-sm">
          <StateMark state={m.state} />
          <p className="break-all text-soft">
            {m.url}, every {interval(m.interval_seconds)}
          </p>
          {m.active_incident_id && (
            <Link className="font-semibold text-petrol underline" to={`/incidents/${m.active_incident_id}`}>
              Open the current incident
            </Link>
          )}
        </div>
        {error && <Alert>{error}</Alert>}
      </div>

      <section className="space-y-6" aria-label="Performance">
        <div className="flex flex-wrap gap-x-5" role="group" aria-label="Period">
          {WINDOWS.map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={window_ === value}
              onClick={() => setWindow(value)}
              className={cn("border-b-2 py-1 text-sm", window_ === value ? "border-petrol font-semibold" : "border-transparent text-soft")}
            >
              {label}
            </button>
          ))}
        </div>
        {stats.error && <Alert>{stats.error}</Alert>}
        {stats.data ? (
          <>
            <Strip buckets={stats.data.series} label={`${m.name}, response time`} tall />
            <Figures stats={stats.data} />
          </>
        ) : (
          <Loading />
        )}
      </section>

      <section>
        <h2 className="mb-3 text-xl font-bold">Incidents</h2>
        {incidents.data?.length ? <IncidentRows items={incidents.data} /> : <p className="text-soft">None recorded.</p>}
      </section>

      <section>
        <h2 className="mb-3 text-xl font-bold">Latest checks</h2>
        {checks.data?.length ? (
          <div className="max-h-96 overflow-auto border-y border-line">
            <table className="w-full text-start text-sm">
              <thead className="sticky top-0 bg-paper text-soft">
                <tr>
                  {["Time", "Result", "Status", "Answered in"].map((h) => (
                    <th key={h} className="py-2 pe-4 text-start font-normal">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {checks.data.map((c) => (
                  <tr key={c.checked_at} className="border-t border-line">
                    <td className="py-2 pe-4 whitespace-nowrap">{moment(c.checked_at)}</td>
                    <td className={cn("py-2 pe-4", !c.ok && "font-semibold text-down")}>{outcome(c)}</td>
                    <td className="py-2 pe-4">{c.status_code ?? "–"}</td>
                    <td className="py-2 whitespace-nowrap">{ms(c.response_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-soft">The first check runs within a few seconds.</p>
        )}
      </section>
    </div>
  );
}

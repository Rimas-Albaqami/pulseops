/** The only page for people without an account, so it speaks to customers, not to the team. */
import { useEffect, useState, type KeyboardEvent, type PointerEvent } from "react";
import { useParams } from "react-router-dom";
import { Loading, StateMark } from "@/components/ui";
import type { Day, PublicStatus } from "@/lib/api";
import { moment, percent, since } from "@/lib/format";
import { useLive } from "@/lib/useLive";

function headline({ checking, services }: PublicStatus) {
  if (!services.length) return "No services are shown yet";
  if (!checking) return "The current state is unknown";
  const names = (state: string) => services.filter((s) => s.state === state).map((s) => s.name);
  const [down, slow, up] = [names("down"), names("slow"), names("up")];
  if (down.length) return down.length === 1 ? `${down[0]} is down` : `${down.length} services are down`;
  if (slow.length) return slow.length === 1 ? `${slow[0]} is slow` : `${slow.length} services are slow`;
  if (up.length === services.length) return "Everything is working";
  return up.length ? "All checked services are working" : "Nothing is being checked right now";
}

const share = (d: Day) => 1 - d.failed / d.checks;
const color = (d: Day) =>
  !d.checks ? "var(--line)" : share(d) >= 0.999 ? "var(--up)" : share(d) >= 0.95 ? "var(--slow)" : "var(--down)";

function describe(d: Day) {
  // Days are counted in UTC, so they are also named in UTC.
  const date = new Date(d.at).toLocaleDateString("en", { day: "numeric", month: "short", timeZone: "UTC" });
  return `${date}: ${d.checks ? `${percent(share(d))} up` : "no checks"}`;
}

function Days({ days, label }: { days: Day[]; label: string }) {
  const [active, setActive] = useState<number | null>(null);
  const keep = (i: number) => Math.min(Math.max(i, 0), days.length - 1);
  const point = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    setActive(keep(Math.floor(((event.clientX - box.left) / box.width) * days.length)));
  };
  const move = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    setActive((i) => keep((i ?? days.length) + step));
  };
  return (
    <div>
      <div
        role="img"
        tabIndex={0}
        aria-label={`${label}. Use the arrow keys for single days.`}
        className="flex h-9 touch-pan-y gap-px sm:gap-0.5"
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={(e) => e.pointerType === "mouse" && setActive(null)}
        onKeyDown={move}
        onBlur={() => setActive(null)}
      >
        {days.map((d, i) => (
          <span
            key={d.at}
            className="min-w-0 flex-1"
            style={{ background: color(d), opacity: active === null || active === i ? 1 : 0.45 }}
          />
        ))}
      </div>
      <p className="mt-1 flex min-h-5 justify-between text-xs text-soft" aria-live="polite">
        {active === null ? (
          <>
            <span>90 days ago</span>
            <span>Today</span>
          </>
        ) : (
          <span className="text-ink">{describe(days[active])}</span>
        )}
      </p>
    </div>
  );
}

export function Status() {
  const { slug } = useParams();
  const { data, error } = useLive<PublicStatus>(`/status/${encodeURIComponent(slug!)}`, 30);
  useEffect(() => {
    if (!data) return;
    const before = document.title;
    document.title = `${data.title} status`;
    return () => void (document.title = before);
  }, [data]);

  return (
    <main className="mx-auto max-w-3xl space-y-12 px-4 py-12 sm:py-16">
      {!data ? (
        error ? (
          <h1 className="text-3xl font-bold tracking-tight">{error}</h1>
        ) : (
          <Loading />
        )
      ) : (
        <>
          <header className="space-y-3">
            <p className="font-semibold break-words">{data.title}</p>
            <h1 className="text-4xl font-bold tracking-tight text-balance break-words sm:text-5xl">
              {error ? "The current state is unknown" : headline(data)}
            </h1>
            {error && <p role="alert">{error} The information below may be out of date.</p>}
          </header>
          {data.services.length > 0 && (
            <ul className="border-t border-line">
              {data.services.map((s, i) => (
                <li key={i} className="space-y-3 border-b border-line py-5">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
                    <h2 className="min-w-0 text-lg font-bold break-words">{s.name}</h2>
                    <p className="flex items-center gap-5 text-sm">
                      <span className="text-soft">{percent(s.uptime)} up</span>
                      {data.checking && !error && <StateMark state={s.state} />}
                    </p>
                  </div>
                  <Days days={s.days} label={`${s.name}, last 90 days: ${percent(s.uptime)} up`} />
                </li>
              ))}
            </ul>
          )}
          <section>
            <h2 className="mb-3 text-xl font-bold">Last 14 days</h2>
            {data.incidents.length === 0 ? (
              <p className="text-soft">No incidents.</p>
            ) : (
              <ul className="space-y-5">
                {data.incidents.map((i, n) => (
                  <li key={n}>
                    <p className="font-semibold break-words">
                      {i.resolved_at
                        ? `${i.service} was ${i.kind} for ${since(i.started_at, i.resolved_at)}`
                        : `${i.service} has been ${i.kind} for ${since(i.started_at)}`}
                    </p>
                    <p className="text-sm text-soft">
                      Started {moment(i.started_at)}.{" "}
                      {i.resolved_at
                        ? `Recovered ${moment(i.resolved_at)}.`
                        : i.being_handled
                          ? "We are working on it."
                          : "Found by the automatic checks."}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <footer className="border-t border-line pt-4 text-sm text-soft">
            Updates by itself. Each bar is one day in UTC: amber below 99.9% up, red below 95%. Checked by
            PulseOps.
          </footer>
        </>
      )}
    </main>
  );
}

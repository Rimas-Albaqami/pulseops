import { Link } from "react-router-dom";
import { Strip } from "@/components/Strip";
import { Alert, ButtonLink, Loading, StateMark, Title } from "@/components/ui";
import type { MonitorSummary } from "@/lib/api";
import { ms, percent } from "@/lib/format";
import { useLive } from "@/lib/useLive";

/** The whole page in one sentence, worst news first. */
function headline(monitors: MonitorSummary[]) {
  const names = (state: string) => monitors.filter((m) => m.state === state).map((m) => m.name);
  const say = (list: string[], one: string, many: string) =>
    list.length === 1 ? `${list[0]} is ${one}` : `${list.length} services are ${many}`;
  const [down, slow, up] = [names("down"), names("slow"), names("up")];
  if (down.length) return say(down, "down", "down");
  if (slow.length) return say(slow, "slow", "slow");
  if (up.length) return up.length === 1 ? `${up[0]} is up` : `All ${up.length} checked services are up`;
  return "Waiting for the first check";
}

export function Services() {
  const { data, error } = useLive<MonitorSummary[]>("/monitors", 5);
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;
  if (!data.length)
    return (
      <div className="max-w-xl space-y-4 py-8">
        <h1 className="text-4xl font-bold tracking-tight">Add the first service to watch</h1>
        <p className="text-soft">
          Use an address that shows whether the service works, such as https://api.example.com/health.
        </p>
        <ButtonLink to="/services/new">Add service</ButtonLink>
      </div>
    );
  return (
    <>
      <Title actions={<ButtonLink to="/services/new">Add service</ButtonLink>}>{headline(data)}</Title>
      {error && <Alert>{error}</Alert>}
      <ul className="border-t border-line">
        {data.map((m) => (
          <li
            key={m.id}
            className="grid gap-x-8 gap-y-3 border-b border-line py-5 md:grid-cols-[15rem_1fr_8rem] md:items-center"
          >
            <div className="min-w-0">
              <Link to={`/services/${m.id}`} className="text-lg font-bold break-words hover:underline">
                {m.name}
              </Link>
              <p>
                <StateMark state={m.state} />
              </p>
            </div>
            <Strip buckets={m.strip} label={`${m.name}, last 24 hours`} />
            <p className="flex gap-4 text-sm md:flex-col md:gap-0 md:text-end">
              <span className="font-semibold">{percent(m.uptime_24h)} up</span>
              <span className="text-soft">{ms(m.median_ms_24h)}</span>
            </p>
          </li>
        ))}
      </ul>
      <p className="text-sm text-soft">
        Each strip shows the last 24 hours. Taller bars are slower answers, full red bars are failures.
      </p>
    </>
  );
}

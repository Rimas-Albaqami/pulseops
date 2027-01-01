import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { IncidentRows } from "@/components/IncidentRows";
import { Alert, Button, Loading, StateMark, Title } from "@/components/ui";
import { api, download, messageOf, type Incident, type IncidentDetail } from "@/lib/api";
import { moment, since } from "@/lib/format";
import { useLive } from "@/lib/useLive";

const PAGE = 25;

export function Incidents() {
  const [limit, setLimit] = useState(PAGE);
  const [error, setError] = useState<string | null>(null);
  const active = useLive<Incident[]>("/incidents?state=active&limit=200", 5);
  const past = useLive<Incident[]>(`/incidents?state=resolved&limit=${limit}`, 15);
  if (!active.data) return active.error ? <Alert>{active.error}</Alert> : <Loading />;
  const count = active.data.length;
  return (
    <div className="space-y-10">
      <div>
        <Title
          actions={
            <Button
              quiet
              onClick={() =>
                download("/incidents/export", "pulseops-incidents.csv").catch((e) => setError(messageOf(e)))
              }
            >
              Download CSV report
            </Button>
          }
        >
          {count === 0 ? "No active incidents" : count === 1 ? "1 active incident" : `${count} active incidents`}
        </Title>
        {error && <Alert>{error}</Alert>}
        {count > 0 && <IncidentRows items={active.data} showName />}
      </div>
      <section>
        <h2 className="mb-3 text-xl font-bold">Resolved</h2>
        {past.data?.length ? (
          <IncidentRows items={past.data} showName />
        ) : (
          <p className="text-soft">{past.data ? "Nothing here yet." : "Loading…"}</p>
        )}
        {past.data?.length === limit && limit < 200 && (
          <Button quiet className="mt-4" onClick={() => setLimit(Math.min(limit * 2, 200))}>
            Show more
          </Button>
        )}
      </section>
    </div>
  );
}

const EVENT: Record<string, string> = {
  opened: "Incident opened",
  escalated: "Service went fully down",
  acknowledged: "Marked as being handled",
  note: "Note",
  resolved: "Recovered",
  paused: "Monitoring paused",
  email: "Email",
  chat: "Chat message",
};

export function IncidentPage() {
  const { id } = useParams();
  const { data, error, reload } = useLive<IncidentDetail>(`/incidents/${id}`, 5);
  const [failed, setFailed] = useState<string | null>(null);
  const [note, setNote] = useState("");
  if (!data) return error ? <Alert>{error}</Alert> : <Loading />;

  const act = async (path: string, body?: unknown) => {
    setFailed(null);
    try {
      await api(`/incidents/${id}/${path}`, "POST", body);
      setNote("");
      reload();
    } catch (e) {
      setFailed(messageOf(e));
    }
  };
  const addNote = (event: FormEvent) => {
    event.preventDefault();
    if (note.trim()) act("notes", { text: note });
  };
  const verb = data.kind === "down" ? "down" : "slow";

  return (
    <div className="max-w-3xl space-y-8">
      <div>
        <Title
          actions={data.status === "open" && <Button onClick={() => act("acknowledge")}>I am handling this</Button>}
        >
          {data.resolved_at
            ? `${data.monitor_name} was ${verb} for ${since(data.started_at, data.resolved_at)}`
            : `${data.monitor_name} has been ${verb} for ${since(data.started_at)}`}
        </Title>
        <div className="-mt-4 space-y-1">
          <StateMark state={data.resolved_at ? "up" : data.kind} />
          <p>{data.cause}</p>
          <Link className="text-sm font-semibold text-petrol underline" to={`/services/${data.monitor_id}`}>
            Service details
          </Link>
        </div>
        {failed && <Alert>{failed}</Alert>}
      </div>
      <dl className="flex flex-wrap gap-x-10 gap-y-3 border-y border-line py-4 text-sm">
        {(
          [
            ["Started", data.started_at],
            ["Noticed", data.detected_at],
            ["Recovered", data.resolved_at],
          ] as const
        ).map(([label, at]) => (
          <div key={label}>
            <dt className="text-soft">{label}</dt>
            <dd className="font-semibold">{at ? moment(at) : "Not yet"}</dd>
          </div>
        ))}
      </dl>
      <section>
        <h2 className="mb-4 text-xl font-bold">Timeline</h2>
        <ol className="space-y-4 border-s-2 border-line ps-5">
          {data.events.map((e, i) => (
            <li key={i}>
              <p className="text-sm text-soft">{moment(e.at)}</p>
              <p className="font-semibold">{EVENT[e.kind] ?? e.kind}</p>
              {e.text && <p className="text-sm break-words whitespace-pre-line">{e.text}</p>}
            </li>
          ))}
        </ol>
      </section>
      <form onSubmit={addNote} className="space-y-2">
        <label htmlFor="note" className="block text-sm font-semibold">
          Add a note
        </label>
        <textarea
          id="note"
          rows={3}
          maxLength={2000}
          className="w-full rounded border border-line bg-sheet p-3 text-base sm:text-sm"
          placeholder="What was the cause? What fixed it?"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <Button type="submit" quiet disabled={!note.trim()}>
          Save note
        </Button>
      </form>
    </div>
  );
}

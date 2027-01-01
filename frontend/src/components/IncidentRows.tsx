import { Link } from "react-router-dom";
import type { Incident } from "@/lib/api";
import { moment, since } from "@/lib/format";
import { StateMark } from "./ui";

const STATUS = { open: "Open", acknowledged: "Being handled", resolved: "Resolved" };

export function IncidentRows({ items, showName }: { items: Incident[]; showName?: boolean }) {
  return (
    <ul className="border-t border-line">
      {items.map((i) => (
        <li key={i.id}>
          <Link
            to={`/incidents/${i.id}`}
            className="grid gap-x-6 gap-y-1 border-b border-line py-4 hover:bg-sheet sm:grid-cols-[6rem_1fr_auto] sm:px-2"
          >
            <StateMark state={i.kind} />
            <span className="min-w-0">
              {showName && <span className="block font-bold break-words">{i.monitor_name}</span>}
              <span className="text-sm">{i.cause}</span>
            </span>
            <span className="text-sm text-soft sm:text-end">
              <span className="font-semibold text-ink">{STATUS[i.status]}</span>
              {i.resolved_at ? ` after ${since(i.started_at, i.resolved_at)}` : `, ${since(i.started_at)} so far`}
              <span className="block">{moment(i.started_at)}</span>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

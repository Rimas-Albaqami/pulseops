/**
 * The chart of PulseOps, drawn like a strip-chart recorder: one bar per time step.
 * Height is the typical response time. A failure fills the full height in red, so an outage
 * is visible without reading numbers, and a gap means that nothing was checked.
 */
import { useState, type KeyboardEvent, type PointerEvent } from "react";
import type { Bucket } from "@/lib/api";
import { ms } from "@/lib/format";
import { cn } from "@/lib/utils";

const color = (b: Bucket) =>
  b.failed ? "var(--down)" : b.slow * 2 > b.checks ? "var(--slow)" : "var(--up)";

function describe(b: Bucket) {
  const time = new Date(b.at).toLocaleString("en", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  if (!b.checks) return `${time}: no checks`;
  const parts = [b.median_ms === null ? "no healthy answer" : `typically ${ms(b.median_ms)}`];
  if (b.failed) parts.push(`${b.failed} of ${b.checks} checks failed`);
  else if (b.slow) parts.push(`${b.slow} of ${b.checks} checks slow`);
  return `${time}: ${parts.join(", ")}`;
}

export function Strip({ buckets, label, tall }: { buckets: Bucket[]; label: string; tall?: boolean }) {
  const [active, setActive] = useState<number | null>(null);
  const top = Math.max(...buckets.map((b) => b.median_ms ?? 0), 1);
  const failures = buckets.reduce((sum, b) => sum + b.failed, 0);
  const checks = buckets.reduce((sum, b) => sum + b.checks, 0);

  const point = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const i = Math.floor(((event.clientX - box.left) / box.width) * buckets.length);
    setActive(Math.min(Math.max(i, 0), buckets.length - 1));
  };
  const move = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    setActive((i) => Math.min(Math.max((i ?? buckets.length) + step, 0), buckets.length - 1));
  };

  return (
    <div>
      <div
        role="img"
        tabIndex={0}
        aria-label={`${label}: ${failures} of ${checks} checks failed. Use the arrow keys for details.`}
        className={cn("flex touch-pan-y items-end border-b border-line", tall ? "h-48 gap-px sm:gap-0.5" : "h-12 gap-px")}
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={(e) => e.pointerType === "mouse" && setActive(null)}
        onKeyDown={move}
        onBlur={() => setActive(null)}
      >
        {buckets.map((b, i) => (
          <span
            key={b.at}
            className="flex h-full min-w-0 flex-1 items-end"
            style={{ background: i === active ? "var(--line)" : undefined }}
          >
            {b.checks > 0 && (
              <span
                className="w-full"
                style={{
                  background: color(b),
                  height: b.failed ? "100%" : `${Math.max(((b.median_ms ?? 0) / top) * 82, 6)}%`,
                }}
              />
            )}
          </span>
        ))}
      </div>
      <p className="mt-1 flex min-h-5 justify-between gap-4 text-xs text-soft" aria-live="polite">
        {active !== null ? (
          <span className="text-ink">{describe(buckets[active])}</span>
        ) : (
          tall && (
            <>
              <span>{new Date(buckets[0].at).toLocaleDateString("en", { day: "numeric", month: "short" })}</span>
              <span>Tallest bar: {ms(top)}</span>
              <span>Now</span>
            </>
          )
        )}
      </p>
    </div>
  );
}

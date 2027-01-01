import { useId, type ComponentProps, type ReactNode } from "react";
import { Link, type LinkProps } from "react-router-dom";
import type { State } from "@/lib/api";
import { STATE } from "@/lib/format";
import { cn } from "@/lib/utils";

const button = (quiet?: boolean) =>
  cn(
    "inline-flex h-10 items-center justify-center rounded px-4 text-sm font-semibold disabled:opacity-60",
    quiet ? "border border-line bg-sheet hover:border-soft" : "bg-petrol text-on-petrol hover:opacity-90",
  );

export function Button({ quiet, className, ...props }: ComponentProps<"button"> & { quiet?: boolean }) {
  return <button type="button" className={cn(button(quiet), className)} {...props} />;
}

export function ButtonLink({ quiet, className, ...props }: LinkProps & { quiet?: boolean }) {
  return <Link className={cn(button(quiet), className)} {...props} />;
}

const control = "h-10 w-full rounded border border-line bg-sheet px-3 text-base sm:text-sm";

export function Field({ label, hint, className, ...props }: ComponentProps<"input"> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-semibold">
        {label}
      </label>
      <input id={id} aria-describedby={hint && `${id}-hint`} className={cn(control, className)} {...props} />
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-soft">
          {hint}
        </p>
      )}
    </div>
  );
}

export function Checkbox({ children, hint, ...props }: ComponentProps<"input"> & { hint?: string }) {
  const id = useId();
  return (
    <div className="space-y-1">
      <label className="flex items-center gap-2 text-sm font-semibold">
        <input type="checkbox" className="size-4 shrink-0 accent-petrol" aria-describedby={hint && id} {...props} />
        <span>{children}</span>
      </label>
      {hint && (
        <p id={id} className="ps-6 text-sm text-soft">
          {hint}
        </p>
      )}
    </div>
  );
}

export function Select({ label, children, ...props }: ComponentProps<"select"> & { label: string }) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-semibold">
        {label}
      </label>
      <select id={id} className={control} {...props}>
        {children}
      </select>
    </div>
  );
}

export function Alert({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="border-s-4 border-down bg-sheet px-4 py-3 text-sm">
      {children}
    </p>
  );
}

export function Notice({ children }: { children: ReactNode }) {
  return <div className="border-s-4 border-petrol bg-sheet px-4 py-3 text-sm">{children}</div>;
}

/** The word is always there, so colour is never the only signal. */
export function StateMark({ state }: { state: State }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm font-semibold">
      <span className="h-4 w-1.5" style={{ background: STATE[state].color }} aria-hidden />
      {STATE[state].label}
    </span>
  );
}

export function Title({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <h1 className="max-w-3xl text-3xl font-bold tracking-tight text-balance sm:text-4xl">{children}</h1>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export const Loading = () => <p role="status">Loading…</p>;

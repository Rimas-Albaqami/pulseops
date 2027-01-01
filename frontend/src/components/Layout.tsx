import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import type { Health } from "@/lib/api";
import { messageOf } from "@/lib/api";
import { useLive } from "@/lib/useLive";
import { cn } from "@/lib/utils";
import { Alert } from "./ui";

const NAV = [
  ["/", "Services"],
  ["/incidents", "Incidents"],
  ["/account", "Account"],
] as const;

export function Layout() {
  const { logout } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const { data: health } = useLive<Health>("/health", 30);
  return (
    <>
      <header className="border-b border-line bg-sheet">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-6 gap-y-1 px-4 py-2">
          <NavLink to="/" className="text-lg font-bold tracking-tight">
            PulseOps
          </NavLink>
          <nav className="order-last flex w-full gap-1 sm:order-none sm:w-auto sm:flex-1">
            {NAV.map(([to, label]) => (
              <NavLink
                key={to}
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  cn(
                    "-mb-2 border-b-2 border-transparent px-3 py-3 text-sm first:ps-0 sm:first:ps-3",
                    isActive ? "border-petrol font-semibold" : "text-soft hover:text-ink",
                  )
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
          <button
            type="button"
            className="ms-auto py-2 text-sm text-soft hover:text-ink"
            onClick={() => logout().catch((e) => setError(messageOf(e)))}
          >
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-5xl space-y-4 px-4 py-10">
        {error && <Alert>{error}</Alert>}
        {health?.worker === "stopped" && (
          <Alert>
            Checks are not running right now, so the states below may be out of date. Start the worker
            service.
          </Alert>
        )}
        <Outlet />
      </main>
    </>
  );
}

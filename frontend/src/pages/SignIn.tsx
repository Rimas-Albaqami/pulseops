import { useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { Strip } from "@/components/Strip";
import { Alert, Button, Field } from "@/components/ui";
import { api, messageOf, type Bucket, type Session } from "@/lib/api";

// An illustration, and labelled as one: 48 half hours with an outage in the middle.
const EXAMPLE: Bucket[] = Array.from({ length: 48 }, (_, i) => {
  const failed = i >= 29 && i <= 31 ? 12 : 0;
  const wave = 120 + 40 * Math.sin(i / 4) + ((i * 37) % 23);
  const late = i >= 26 && i < 29 ? 260 : 0;
  return {
    at: new Date(Date.UTC(2026, 0, 1) + i * 1_800_000).toISOString(),
    checks: 30,
    failed,
    slow: late ? 25 : 0,
    median_ms: failed ? null : Math.round(wave + late),
    p95_ms: null,
  };
});

export function SignIn({ mode }: { mode: "login" | "register" }) {
  const { user, startSession } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const register = mode === "register";
  if (user) return <Navigate to="/" replace />;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = Object.fromEntries(new FormData(event.currentTarget));
      startSession(await api<Session>(`/auth/${mode}`, "POST", body));
    } catch (e) {
      setError(messageOf(e));
      setBusy(false);
    }
  }

  const action = register ? "Create account" : "Sign in";
  return (
    <div className="mx-auto grid min-h-screen max-w-5xl content-center gap-12 px-4 py-12 md:grid-cols-[3fr_2fr] md:items-center">
      <div>
        <p className="text-lg font-bold tracking-tight">PulseOps</p>
        <h1 className="mt-6 text-4xl font-bold tracking-tight text-balance sm:text-5xl">
          Know your API is down before your customers tell you
        </h1>
        <p className="mt-4 max-w-prose text-soft">
          PulseOps calls your services around the clock, records when each outage starts and ends, and
          emails you both times.
        </p>
        <div className="mt-10">
          <Strip buckets={EXAMPLE} label="Example of one day" />
          <p className="text-sm text-soft">Example day: the service slows down, fails, then recovers.</p>
        </div>
      </div>
      <form onSubmit={submit} className="space-y-4 border-t-4 border-petrol bg-sheet p-6">
        <h2 className="text-xl font-bold">{action}</h2>
        {error && <Alert>{error}</Alert>}
        {register && <Field label="Full name" name="full_name" required minLength={2} maxLength={100} autoComplete="name" />}
        <Field label="Email" name="email" type="email" required autoComplete="email" />
        <Field
          label="Password"
          name="password"
          type="password"
          required
          minLength={register ? 8 : 1}
          maxLength={128}
          autoComplete={register ? "new-password" : "current-password"}
          hint={register ? "At least 8 characters, with a letter and a number." : undefined}
        />
        <Button type="submit" className="w-full" disabled={busy}>
          {action}
        </Button>
        <p className="text-sm text-soft">
          {register ? "Already have an account? " : "New here? "}
          <Link className="font-semibold text-petrol underline" to={register ? "/login" : "/register"}>
            {register ? "Sign in" : "Create account"}
          </Link>
        </p>
      </form>
    </div>
  );
}

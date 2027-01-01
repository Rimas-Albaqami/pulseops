import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { Alert, Button, Field, Notice, Title } from "@/components/ui";
import { api, messageOf, type Health, type Session, type User } from "@/lib/api";
import { useLive } from "@/lib/useLive";

function Form({
  title,
  action,
  done,
  onSave,
  children,
}: {
  title: string;
  action: string;
  done: string;
  onSave: (data: Record<string, FormDataEntryValue>) => Promise<void>;
  children: ReactNode;
}) {
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setResult(null);
    try {
      await onSave(Object.fromEntries(new FormData(form)));
      setResult({ ok: true, text: done });
      if (title === "Password") form.reset();
    } catch (e) {
      setResult({ ok: false, text: messageOf(e) });
    }
  }
  return (
    <form onSubmit={submit} className="space-y-4 border-t border-line pt-6">
      <h2 className="text-lg font-bold">{title}</h2>
      {children}
      {result && (result.ok ? <p role="status">{result.text}</p> : <Alert>{result.text}</Alert>)}
      <Button type="submit">{action}</Button>
    </form>
  );
}

function AlertEmail({ user }: { user: User }) {
  const { setUser } = useAuth();
  const { data: health } = useLive<Health>("/health", 60);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    // The link may have been opened in another tab since this one loaded.
    if (!user.email_verified_at) api<User>("/users/me").then(setUser, () => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <section className="space-y-3 border-t border-line pt-6">
      <h2 className="text-lg font-bold">Alert email</h2>
      <p>
        {user.email}: <strong>{user.email_verified_at ? "confirmed" : "not confirmed"}</strong>
      </p>
      {health && !health.email && (
        <Notice>
          This server has no mail server set up, so nothing is emailed. Incidents are still recorded here.
        </Notice>
      )}
      {!user.email_verified_at && (
        <>
          <p className="text-sm text-soft">Alerts start after you open the link we emailed you.</p>
          <Button
            quiet
            onClick={() =>
              api("/users/me/confirmation", "POST").then(
                () => setMessage("A new link is on its way."),
                (e) => setMessage(messageOf(e)),
              )
            }
          >
            Send a new link
          </Button>
          {message && <p role="status">{message}</p>}
        </>
      )}
    </section>
  );
}

export function Account() {
  const { user, setUser, startSession } = useAuth();
  return (
    <div className="max-w-md space-y-8">
      <Title>Account</Title>
      <AlertEmail user={user!} />
      <Form
        title="Name"
        action="Save name"
        done="Saved."
        onSave={async (data) => setUser(await api<User>("/users/me", "PATCH", data))}
      >
        <Field label="Full name" name="full_name" defaultValue={user!.full_name} required minLength={2} maxLength={100} />
      </Form>
      <Form
        title="Password"
        action="Change password"
        done="Changed. Other devices were signed out."
        onSave={async (data) => startSession(await api<Session>("/users/me/password", "POST", data))}
      >
        <Field label="Current password" name="current_password" type="password" required autoComplete="current-password" />
        <Field label="New password" name="new_password" type="password" required minLength={8} maxLength={128} autoComplete="new-password" hint="At least 8 characters, with a letter and a number." />
      </Form>
    </div>
  );
}

export function ConfirmEmail() {
  const [text, setText] = useState("Confirming…");
  useEffect(() => {
    api("/auth/confirm-email", "POST", { token: location.hash.slice(1) }).then(
      () => setText("Your email is confirmed. Alerts will arrive there."),
      (e) => setText(messageOf(e)),
    );
  }, []);
  return (
    <main className="mx-auto max-w-xl space-y-6 px-4 py-24">
      <div aria-live="polite">
        <h1 className="text-3xl font-bold tracking-tight">{text}</h1>
      </div>
      <Link to="/" className="font-semibold text-petrol underline">
        Go to PulseOps
      </Link>
    </main>
  );
}

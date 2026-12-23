import { KeyRound, LogOut } from "lucide-react";
import { type FormEvent, useState } from "react";
import { api, type User } from "./api";
import { Problem } from "./Parts";

function NewPassword({ label }: { label: string }) {
  return (
    <label>
      {label}
      <input
        name="password"
        type="password"
        autoComplete="new-password"
        required
        minLength={12}
        maxLength={200}
      />
    </label>
  );
}

/** Sends a password form, and says what happened. */
function useSend(path: string, method: string, saved: string) {
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    setDone("");
    try {
      await api(path, method, Object.fromEntries(new FormData(form)));
      form.reset();
      setDone(saved);
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return { error, done, busy, submit };
}

export function AccountPage({ me, signOut }: { me: User; signOut: () => void }) {
  const { error, done, busy, submit } = useSend(
    "/password",
    "POST",
    "Password changed. Other devices are signed out.",
  );
  return (
    <>
      <h1>My account</h1>
      <div className="bento">
        <section className="tile account">
          <h2>{me.name}</h2>
          <p>{me.email}</p>
          <button className="plain" onClick={signOut}>
            <LogOut size={18} aria-hidden /> Sign out
          </button>
        </section>
        <form className="tile account" onSubmit={submit}>
          <h2>Change password</h2>
          <input type="hidden" autoComplete="username" value={me.email} readOnly />
          <label>
            Old password
            <input
              name="old"
              type="password"
              autoComplete="current-password"
              required
              maxLength={200}
            />
          </label>
          <NewPassword label="New password, 12 or more characters" />
          <Problem>{error}</Problem>
          <button disabled={busy}>Change password</button>
          {done && <p role="status">{done}</p>}
        </form>
      </div>
    </>
  );
}

export function ResetPassword({ user }: { user: User }) {
  const [open, setOpen] = useState(false);
  const { error, done, busy, submit } = useSend(
    `/users/${user.id}/password`,
    "PUT",
    `Saved. Tell ${user.name} the new password.`,
  );
  if (!open)
    return (
      <button className="plain reset" onClick={() => setOpen(true)}>
        <KeyRound size={18} aria-hidden /> Set a new password
      </button>
    );
  return (
    <form className="reset" onSubmit={submit}>
      <NewPassword label={`New password for ${user.name}, 12 or more characters`} />
      <button disabled={busy}>Save password</button>
      <Problem>{error}</Problem>
      {done && <p role="status">{done}</p>}
    </form>
  );
}

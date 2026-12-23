import { type FormEvent, useState } from "react";
import { api } from "./api";
import { Problem } from "./Parts";

export function LoginPage({ demo, done }: { demo: boolean; done: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(path: string, body?: unknown) {
    setBusy(true);
    setError("");
    try {
      await api(path, "POST", body);
      done();
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send("/login", Object.fromEntries(new FormData(event.currentTarget)));
  }

  return (
    <main className="login">
      <a href="/" className="brand">
        <img src="/icon.svg" alt="" width="36" height="36" />
        <span>Invoice check</span>
      </a>
      <div className="papers" aria-hidden="true">
        <span>Order</span>
        <span>Delivery</span>
        <span>Bill</span>
      </div>
      <form className="tile" onSubmit={submit}>
        <h1>Sign in</h1>
        <label>
          Email
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Password
          <input name="password" type="password" autoComplete="current-password" required />
        </label>
        <Problem>{error}</Problem>
        <button disabled={busy}>Sign in</button>
        {demo && (
          <button type="button" className="plain" disabled={busy} onClick={() => send("/demo")}>
            Look around with sample bills
          </button>
        )}
      </form>
    </main>
  );
}

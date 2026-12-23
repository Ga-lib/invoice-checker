import { type FormEvent, useState } from "react";
import { api, type Role, type User, useApi } from "./api";
import { Loading, Problem } from "./Parts";
import { ResetPassword } from "./AccountPage";

const ROLES: Record<Role, string> = {
  viewer: "Can look",
  reviewer: "Can check and approve",
  admin: "Can also manage people",
};
const OPTIONS = Object.entries(ROLES).map(([role, text]) => (
  <option key={role} value={role}>
    {text}
  </option>
));

export function UsersPage({ me }: { me: User }) {
  const { data, error, load } = useApi<User[]>("/users");
  const [problem, setProblem] = useState("");
  const [added, setAdded] = useState("");
  if (!data) return error ? <Problem>{error}</Problem> : <Loading />;

  async function send(path: string, method: string, body: unknown) {
    setProblem("");
    setAdded("");
    try {
      await api(path, method, body);
      await load();
      return true;
    } catch (failure) {
      setProblem((failure as Error).message);
      return false;
    }
  }

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = Object.fromEntries(new FormData(form));
    if (await send("/users", "POST", body)) {
      form.reset();
      setAdded(`${body.name} can sign in now.`);
    }
  }

  return (
    <>
      <h1>People</h1>
      <Problem>{problem}</Problem>
      <div className="bento people">
        <ul className="tile">
          {data.map((user) => (
            <li key={user.id} className={user.active ? "" : "off"}>
              <span className="face" aria-hidden="true">
                {user.name[0]?.toUpperCase()}
              </span>
              <span className="who">
                <b>{user.name}</b>
                <span>{user.email}</span>
              </span>
              <select
                aria-label={`Role of ${user.name}`}
                value={user.role}
                disabled={user.id === me.id}
                onChange={(event) =>
                  send(`/users/${user.id}`, "PUT", {
                    role: event.target.value,
                    active: user.active,
                  })
                }
              >
                {OPTIONS}
              </select>
              <button
                className="plain"
                disabled={user.id === me.id}
                onClick={() =>
                  send(`/users/${user.id}`, "PUT", { role: user.role, active: !user.active })
                }
              >
                {user.active ? "Switch off" : "Switch on"}
              </button>
              {user.id !== me.id && user.email !== "demo@example.com" && (
                <ResetPassword user={user} />
              )}
            </li>
          ))}
        </ul>
        <form className="tile add" onSubmit={add}>
          <h2>Add a person</h2>
          <label>
            Name
            <input name="name" required maxLength={100} />
          </label>
          <label>
            Email
            <input name="email" type="email" required maxLength={200} />
          </label>
          <label>
            First password, 12 or more characters
            <input
              name="password"
              type="password"
              autoComplete="new-password"
              required
              minLength={12}
              maxLength={200}
            />
          </label>
          <label>
            Role
            <select name="role" defaultValue="reviewer">
              {OPTIONS}
            </select>
          </label>
          <button>Add person</button>
          {added && <p role="status">{added}</p>}
        </form>
      </div>
    </>
  );
}

import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../lib/api";
import { ROLE_LABEL } from "../lib/labels";
import type { Role, User } from "../lib/types";

const ROLES_FOR_SITE: Role[] = ["health_worker", "clinician", "admin"];

export function UsersPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("health_worker");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      setUsers(await api<User[]>("/users"));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load users.");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/users", { method: "POST", json: { email, full_name: name, role, password } });
      setEmail("");
      setName("");
      setPassword("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the account.");
    } finally {
      setBusy(false);
    }
  }

  async function toggle(u: User) {
    setError(null);
    try {
      await api(`/users/${u.id}`, { method: "PATCH", json: { active: !u.active } });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not change the account.");
    }
  }

  return (
    <>
      <h1>Users</h1>
      {error && <p className="error" role="alert">{error}</p>}

      <ul className="list">
        {users.map((u) => (
          <li key={u.id} className="row between">
            <span>
              <strong>{u.full_name || u.email}</strong>
              <br />
              <span className="muted small">{u.email} · {ROLE_LABEL[u.role]} · {u.active ? "Active" : "Deactivated"}</span>
            </span>
            <button type="button" className="secondary small-btn" onClick={() => void toggle(u)}>
              {u.active ? "Deactivate" : "Reactivate"}
            </button>
          </li>
        ))}
      </ul>

      <h2>Add an account</h2>
      <form className="card" onSubmit={create}>
        <label><span>Email</span><input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label><span>Full name</span><input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label>
          <span>Role</span>
          <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES_FOR_SITE.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </select>
        </label>
        <label>
          <span>Temporary password (at least 12 characters)</span>
          <input type="password" minLength={12} required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button type="submit" disabled={busy}>{busy ? "Saving…" : "Create account"}</button>
      </form>
    </>
  );
}

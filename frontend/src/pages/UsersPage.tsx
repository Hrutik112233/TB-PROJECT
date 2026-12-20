import { useEffect, useState, type FormEvent } from "react";
import { createUser, listUsers, setUserActive } from "../api/users";
import { messageOf } from "../lib/errors";
import { ROLE_LABEL } from "../lib/labels";
import type { Role, User } from "../lib/types";

const ROLES_FOR_SITE: Role[] = ["health_worker", "clinician", "admin"];

export function UsersPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      setUsers(await listUsers());
      setError(null);
    } catch (err) {
      setError(messageOf(err, "Could not load users."));
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function toggle(user: User) {
    setError(null);
    try {
      await setUserActive(user.id, !user.active);
      await load();
    } catch (err) {
      setError(messageOf(err, "Could not change the account."));
    }
  }

  return (
    <>
      <h1>Users</h1>
      {error && <p className="error" role="alert">{error}</p>}
      <UserList users={users} onToggle={toggle} />
      <h2>Add an account</h2>
      <NewUserForm onCreated={load} onError={setError} />
    </>
  );
}

function UserList({ users, onToggle }: { users: User[]; onToggle: (u: User) => void }) {
  return (
    <ul className="list">
      {users.map((u) => (
        <li key={u.id} className="row between">
          <span>
            <strong>{u.full_name || u.email}</strong>
            <br />
            <span className="muted small">{u.email} · {ROLE_LABEL[u.role]} · {u.active ? "Active" : "Deactivated"}</span>
          </span>
          <button type="button" className="secondary small-btn" onClick={() => onToggle(u)}>
            {u.active ? "Deactivate" : "Approve"}
          </button>
        </li>
      ))}
    </ul>
  );
}

function NewUserForm({ onCreated, onError }: { onCreated: () => Promise<void>; onError: (m: string) => void }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("health_worker");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await createUser({ email, full_name: name, role, password });
      setEmail("");
      setName("");
      setPassword("");
      await onCreated();
    } catch (err) {
      onError(messageOf(err, "Could not create the account."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={submit}>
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
  );
}

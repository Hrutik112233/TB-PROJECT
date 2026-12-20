import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { requestAccount } from "../api/auth";
import { messageOf } from "../lib/errors";
import { useAuth } from "../lib/auth";
import { ApiError } from "../lib/api";

type Tab = "login" | "register";

// Centred sign-in card: log in, request an account, or start the free trial.
export function LoginPage() {
  const { user, startTrial } = useAuth();
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>("login");
  const [trialBusy, setTrialBusy] = useState(false);
  const [trialError, setTrialError] = useState<string | null>(null);

  if (user) return <Navigate to="/encounters" replace />;

  async function onTrial() {
    setTrialBusy(true);
    setTrialError(null);
    try {
      await startTrial();
      navigate("/encounters", { replace: true });
    } catch (err) {
      setTrialError(messageOf(err, "The free trial is unavailable right now."));
    } finally {
      setTrialBusy(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card" aria-labelledby="login-title">
        <div className="hero" aria-hidden="true">
          <svg viewBox="0 0 300 60" className="ecg">
            <path d="M0 32 H60 L72 32 L80 14 L92 50 L102 24 L110 32 H150 L160 32 L168 18 L178 46 L188 32 H300" />
          </svg>
        </div>
        <h1 id="login-title">TB Screening</h1>
        <p className="lede">Screening support for health teams</p>

        <div className="tabs" role="tablist" aria-label="Account">
          <button type="button" role="tab" aria-selected={tab === "login"} onClick={() => setTab("login")}>
            Log in
          </button>
          <button type="button" role="tab" aria-selected={tab === "register"} onClick={() => setTab("register")}>
            Create account
          </button>
        </div>

        {tab === "login" ? <LoginForm /> : <RegisterForm />}

        <div className="divider">or</div>

        <div className="trial-box">
          <strong>New here? Try it free</strong>
          <p className="small muted" style={{ margin: "4px 0 10px" }}>
            Sample patients only. No sign-up needed.
          </p>
          <button type="button" onClick={() => void onTrial()} disabled={trialBusy}>
            {trialBusy ? "Starting trial…" : "Start free trial"}
          </button>
          {trialError && <p className="error" role="alert">{trialError}</p>}
        </div>

        <p className="fine">Screening support only. This tool does not diagnose tuberculosis.</p>
      </section>
    </main>
  );
}

function LoginForm() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      navigate("/encounters", { replace: true });
    } catch (err) {
      setError(loginMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} aria-describedby={error ? "login-error" : undefined}>
      <label>
        <span>Email</span>
        <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label>
        <span>Password</span>
        <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </label>
      {error && <p id="login-error" className="error" role="alert">{error}</p>}
      <button type="submit" disabled={busy} style={{ width: "100%" }}>{busy ? "Logging in…" : "Log in"}</button>
    </form>
  );
}

function loginMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 423) return "This account is locked for a short time after several failed attempts. Try again later.";
    if (err.status === 403) return err.message;
    if (err.status === 401) return "Email or password is not correct.";
  }
  return "Could not reach the server. Check your connection and try again.";
}

function RegisterForm() {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [siteCode, setSiteCode] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await requestAccount({ email, password, full_name: fullName, site_code: siteCode.trim() });
      setDone(res.message);
    } catch (err) {
      setError(messageOf(err, "Could not send the request. Try again."));
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <div role="status" className="card" style={{ textAlign: "center" }}>
        <strong>Request received</strong>
        <p className="muted small">{done} You can log in once it is approved.</p>
      </div>
    );
  }

  return (
    <form onSubmit={onSubmit}>
      <label>
        <span>Full name</span>
        <input required minLength={2} value={fullName} onChange={(e) => setFullName(e.target.value)} />
      </label>
      <label>
        <span>Email</span>
        <input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label>
        <span>Site code</span>
        <input required minLength={2} value={siteCode} onChange={(e) => setSiteCode(e.target.value)} placeholder="Ask your administrator" />
      </label>
      <label>
        <span>Password (at least 12 characters)</span>
        <input type="password" autoComplete="new-password" minLength={12} required value={password} onChange={(e) => setPassword(e.target.value)} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <button type="submit" disabled={busy} style={{ width: "100%" }}>{busy ? "Sending…" : "Request account"}</button>
      <p className="muted small" style={{ marginTop: 10 }}>
        New accounts are reviewed by your site administrator before they can be used.
      </p>
    </form>
  );
}

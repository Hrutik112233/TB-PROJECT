import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { CATEGORY_LABEL, REFERRAL_LABEL, STATUS_LABEL } from "../lib/labels";
import type { ListItem, Page } from "../lib/types";

interface Filters {
  status: string;
  risk_category: string;
  referral_status: string;
  from: string;
  to: string;
}

const EMPTY: Filters = { status: "", risk_category: "", referral_status: "", from: "", to: "" };

function queryString(filters: Filters, cursor: string | null): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(filters)) if (v) params.set(k, v);
  if (cursor) params.set("cursor", cursor);
  const s = params.toString();
  return s ? `?${s}` : "";
}

export function EncounterListPage() {
  const { user } = useAuth();
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [items, setItems] = useState<ListItem[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const deidentified = user?.role === "researcher";

  async function load(nextCursor: string | null, replace: boolean) {
    setLoading(true);
    setError(null);
    try {
      const page = await api<Page<ListItem>>(`/encounters${queryString(filters, nextCursor)}`);
      setItems((prev) => (replace ? page.items : [...prev, ...page.items]));
      setCursor(page.next_cursor);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load cases.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load(null, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filters]);

  return (
    <>
      <div className="row between">
        <h1>{deidentified ? "Cases (de-identified)" : "Cases"}</h1>
        {(user?.role === "health_worker" || user?.role === "admin") && (
          <Link className="button" to="/encounters/new">New screening</Link>
        )}
      </div>

      <details className="card">
        <summary><strong>Filter cases</strong></summary>
        <div className="stack" style={{ marginTop: 12 }}>
          <label>
            <span>Status</span>
            <select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
              <option value="">Any</option>
              {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <label>
            <span>Risk</span>
            <select value={filters.risk_category} onChange={(e) => setFilters({ ...filters, risk_category: e.target.value })}>
              <option value="">Any</option>
              {Object.entries(CATEGORY_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <label>
            <span>Referral</span>
            <select value={filters.referral_status} onChange={(e) => setFilters({ ...filters, referral_status: e.target.value })}>
              <option value="">Any</option>
              {Object.entries(REFERRAL_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <div className="row">
            <label style={{ flex: "1 1 160px" }}>
              <span>From</span>
              <input type="date" value={filters.from} onChange={(e) => setFilters({ ...filters, from: e.target.value })} />
            </label>
            <label style={{ flex: "1 1 160px" }}>
              <span>To</span>
              <input type="date" value={filters.to} onChange={(e) => setFilters({ ...filters, to: e.target.value })} />
            </label>
          </div>
          <button type="button" className="secondary" onClick={() => setFilters(EMPTY)}>Clear filters</button>
        </div>
      </details>

      {error && <p className="error" role="alert">{error}</p>}
      {!loading && items.length === 0 && !error && <p className="muted">No cases match.</p>}

      <ul className="list" aria-label="Cases">
        {items.map((item, index) => (
          // Researcher rows carry no ID, so position is the only stable key.
          <li key={item.id ?? index}>
            <CaseRow item={item} deidentified={deidentified} />
          </li>
        ))}
      </ul>

      {cursor && (
        <button type="button" className="secondary" disabled={loading} onClick={() => void load(cursor, false)}>
          {loading ? "Loading…" : "Load more"}
        </button>
      )}
    </>
  );
}

function CaseRow({ item, deidentified }: { item: ListItem; deidentified: boolean }) {
  const body = (
    <>
      <div className="row between">
        <span>
          {deidentified ? "Screening" : item.patient_pseudo_id}
          <span className="muted"> · {item.encounter_date}</span>
        </span>
        <span className="muted small">{STATUS_LABEL[item.status]}</span>
      </div>
      {item.risk_category && (
        <div className="small">
          <span className={`cat-${item.risk_category}`}><strong>{CATEGORY_LABEL[item.risk_category]}</strong></span>
          {item.referral_status && <span className="muted"> · Referral: {REFERRAL_LABEL[item.referral_status]}</span>}
        </div>
      )}
    </>
  );
  if (deidentified) return <div>{body}</div>;
  return <Link to={`/encounters/${item.id}`} style={{ display: "block", textDecoration: "none", color: "inherit" }}>{body}</Link>;
}

import { useState } from "react";
import { Link } from "react-router-dom";
import type { EncounterFilters } from "../api/encounters";
import { LiveStatus } from "../components/LiveStatus";
import { useEncounterList } from "../hooks/useEncounterList";
import { useAuth } from "../lib/auth";
import { CATEGORY_LABEL, REFERRAL_LABEL, STATUS_LABEL } from "../lib/labels";
import { canCreateEncounter, isDeidentifiedView } from "../lib/policy";
import type { ListItem } from "../lib/types";

const EMPTY: EncounterFilters = { status: "", risk_category: "", referral_status: "", from: "", to: "" };

export function EncounterListPage() {
  const { user } = useAuth();
  const [filters, setFilters] = useState<EncounterFilters>(EMPTY);
  const list = useEncounterList(filters);
  const deidentified = user ? isDeidentifiedView(user.role) : false;

  return (
    <>
      <div className="row between">
        <h1>{deidentified ? "Cases (de-identified)" : "Cases"}</h1>
        {user && canCreateEncounter(user.role) && (
          <Link className="button" to="/encounters/new">New screening</Link>
        )}
      </div>

      <FilterPanel filters={filters} onChange={setFilters} />

      <LiveStatus updatedAt={list.updatedAt} busy={list.busy} />

      {list.error && <p className="error" role="alert">{list.error}</p>}
      {!list.loading && list.items.length === 0 && !list.error && <p className="muted">No cases match.</p>}

      <ul className="list" aria-label="Cases">
        {list.items.map((item, index) => (
          // De-identified rows carry no ID, so position is the only stable key.
          <li key={item.id ?? index} className="fade-in">
            <CaseRow item={item} deidentified={deidentified} />
          </li>
        ))}
      </ul>

      {list.hasMore && (
        <button type="button" className="secondary" disabled={list.loading} onClick={() => void list.loadMore()}>
          {list.loading ? "Loading…" : "Load more"}
        </button>
      )}
    </>
  );
}

function FilterPanel({ filters, onChange }: { filters: EncounterFilters; onChange: (f: EncounterFilters) => void }) {
  const set = (patch: Partial<EncounterFilters>) => onChange({ ...filters, ...patch });
  return (
    <details className="card">
      <summary><strong>Filter cases</strong></summary>
      <div className="stack" style={{ marginTop: 12 }}>
        <SelectField label="Status" value={filters.status} onChange={(v) => set({ status: v })} options={STATUS_LABEL} />
        <SelectField label="Risk" value={filters.risk_category} onChange={(v) => set({ risk_category: v })} options={CATEGORY_LABEL} />
        <SelectField label="Referral" value={filters.referral_status} onChange={(v) => set({ referral_status: v })} options={REFERRAL_LABEL} />
        <div className="row">
          <label style={{ flex: "1 1 160px" }}>
            <span>From</span>
            <input type="date" value={filters.from} onChange={(e) => set({ from: e.target.value })} />
          </label>
          <label style={{ flex: "1 1 160px" }}>
            <span>To</span>
            <input type="date" value={filters.to} onChange={(e) => set({ to: e.target.value })} />
          </label>
        </div>
        <button type="button" className="secondary" onClick={() => onChange(EMPTY)}>Clear filters</button>
      </div>
    </details>
  );
}

function SelectField({ label, value, onChange, options }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Record<string, string>;
}) {
  return (
    <label>
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Any</option>
        {Object.entries(options).map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </select>
    </label>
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
  return (
    <Link to={`/encounters/${item.id}`} style={{ display: "block", textDecoration: "none", color: "inherit" }}>
      {body}
    </Link>
  );
}

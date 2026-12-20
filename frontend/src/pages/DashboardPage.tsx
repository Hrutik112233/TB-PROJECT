import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { CATEGORY_LABEL, formatRate, formatSeconds } from "../lib/labels";
import type { DashboardMetrics } from "../lib/types";

export function DashboardPage() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [data, setData] = useState<DashboardMetrics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams();
    if (from) params.set("from", from);
    if (to) params.set("to", to);
    const qs = params.toString() ? `?${params}` : "";
    api<DashboardMetrics>(`/dashboard${qs}`)
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Could not load the dashboard."));
  }, [from, to]);

  async function exportCsv() {
    setExporting(true);
    try {
      const params = new URLSearchParams();
      if (from) params.set("from", from);
      if (to) params.set("to", to);
      const qs = params.toString() ? `?${params}` : "";
      const blob = await api<Blob>(`/exports/aggregate.csv${qs}`, { raw: true });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "aggregate.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Export failed.");
    } finally {
      setExporting(false);
    }
  }

  return (
    <>
      <div className="row between">
        <h1>Dashboard</h1>
        <button type="button" className="secondary" onClick={() => void exportCsv()} disabled={exporting}>
          {exporting ? "Exporting…" : "Download CSV"}
        </button>
      </div>
      <p className="muted small">{data?.scope === "all_sites" ? "All sites, de-identified totals." : "Your site."}</p>

      <div className="row">
        <label style={{ flex: "1 1 160px" }}>
          <span>From</span>
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label style={{ flex: "1 1 160px" }}>
          <span>To</span>
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
      </div>

      {error && <p className="error" role="alert">{error}</p>}

      {data && (
        <>
          <div className="metrics" style={{ marginTop: 16 }}>
            <Metric label="Screenings started" value={data.encounters_created} />
            <Metric label="Submitted" value={data.encounters_submitted} />
            <Metric label="Results ready" value={data.encounters_complete} />
            <Metric label="Failed" value={data.encounters_failed} />
            <Metric label="Flagged uncertain" value={formatRate(data.flagged_uncertain_rate)} />
            <Metric label="Referred" value={formatRate(data.referral_rate)} />
            <Metric label="Referrals completed" value={formatRate(data.referral_completion_rate)} />
            <Metric label="Median time to result" value={formatSeconds(data.median_seconds_to_result)} />
            <Metric label="95th percentile time" value={formatSeconds(data.p95_seconds_to_result)} />
            <Metric label="Active health workers" value={data.active_health_workers} />
          </div>

          <h2>Risk categories</h2>
          <ul className="list">
            {Object.entries(CATEGORY_LABEL).map(([k, label]) => (
              <li key={k} className="row between">
                <span className={`cat-${k}`}>{label}</span>
                <strong>{data.risk_categories[k] ?? 0}</strong>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function Metric({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="metric">
      <div className="muted small">{label}</div>
      <div className="metric__value">{value}</div>
    </div>
  );
}

import { useState } from "react";
import type { DateRange } from "../api/dashboard";
import { getAggregateCsv } from "../api/dashboard";
import { CountUp, RiskBars } from "../components/Motion";
import { LiveStatus } from "../components/LiveStatus";
import { useDashboard } from "../hooks/useDashboard";
import { messageOf } from "../lib/errors";
import { formatRate, formatSeconds } from "../lib/labels";
import { useAuth } from "../lib/auth";
import { isDeidentifiedView } from "../lib/policy";

export function DashboardPage() {
  const { user } = useAuth();
  const [range, setRange] = useState<DateRange>({});
  const { data, error: loadError, updatedAt, refresh } = useDashboard(range);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  async function exportCsv() {
    setExporting(true);
    setExportError(null);
    try {
      const blob = await getAggregateCsv(range);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "aggregate.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setExportError(messageOf(err, "Export failed."));
    } finally {
      setExporting(false);
    }
  }

  const scopeLabel = user && isDeidentifiedView(user.role) ? "all sites, de-identified" : "your site";
  const error = loadError ?? exportError;

  return (
    <>
      <div className="row between">
        <h1>Dashboard</h1>
        <button type="button" className="secondary" onClick={() => void exportCsv()} disabled={exporting}>
          {exporting ? "Exporting…" : "Download CSV"}
        </button>
      </div>

      <LiveStatus updatedAt={updatedAt} label={scopeLabel} />

      <DateRangePicker value={range} onChange={setRange} />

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

          <h2>Risk mix</h2>
          <RiskBars counts={data.risk_categories} />
        </>
      )}
      <button type="button" className="secondary" style={{ marginTop: 12 }} onClick={() => void refresh()}>
        Refresh now
      </button>
    </>
  );
}

function DateRangePicker({ value, onChange }: { value: DateRange; onChange: (r: DateRange) => void }) {
  return (
    <div className="row">
      <label style={{ flex: "1 1 160px" }}>
        <span>From</span>
        <input type="date" value={value.from ?? ""} onChange={(e) => onChange({ ...value, from: e.target.value })} />
      </label>
      <label style={{ flex: "1 1 160px" }}>
        <span>To</span>
        <input type="date" value={value.to ?? ""} onChange={(e) => onChange({ ...value, to: e.target.value })} />
      </label>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="metric fade-in">
      <div className="muted small">{label}</div>
      <div className="metric__value">{typeof value === "number" ? <CountUp value={value} /> : value}</div>
    </div>
  );
}

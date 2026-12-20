import { CATEGORY_LABEL, CONFIDENCE_REASON_LABEL, RECOMMENDATION_LABEL, factorValue, strengthLabel } from "../lib/labels";
import type { ResultView as Result } from "../lib/types";

// Section order is fixed by SPEC §10.3.
export function ResultView({ result }: { result: Result }) {
  const uncertain = result.confidence_band === "LOW";
  const recommendation = result.effective_recommendation ?? result.recommendation;
  const overridden = result.effective_recommendation && result.effective_recommendation !== result.recommendation;

  return (
    <section aria-labelledby="result-heading" className="stack">
      <h2 id="result-heading">Result</h2>

      {result.model.is_placeholder && (
        <p className="dev-banner" role="alert">
          DEVELOPMENT MODEL. Not trained on clinical data. Do not use these results for care.
        </p>
      )}

      <p className="disclaimer">{result.disclaimer}</p>

      <div className="card">
        <div className={`result-category cat-${result.risk_category}`}>{CATEGORY_LABEL[result.risk_category]}</div>
        {uncertain ? (
          <div className="uncertain-box" role="status">
            <strong>Why this result is uncertain:</strong>
            <ul className="small" style={{ margin: "6px 0 0", paddingLeft: 18 }}>
              {result.confidence_reasons.map((r) => (
                <li key={r}>{CONFIDENCE_REASON_LABEL[r] ?? r}</li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="muted small">High confidence in this screening result.</p>
        )}
      </div>

      <div className="card">
        <h3 style={{ margin: "0 0 6px", fontSize: "1.05rem" }}>What influenced this result</h3>
        {result.factors.length === 0 && <p className="muted">No single factor stood out.</p>}
        {result.factors.map((f) => (
          <div key={`${f.source}-${f.feature}`} className="factor">
            <strong>{f.label}</strong>{" "}
            <span className="small">
              {f.direction === "increases_risk" ? "raises concern" : "lowers concern"} · {strengthLabel(f.strength).toLowerCase()}
            </span>
            <div className="muted small">Value: {factorValue(f.feature, f.value)}</div>
          </div>
        ))}
      </div>

      <div className="card card--surface">
        <strong>Recommended next step:</strong> {RECOMMENDATION_LABEL[recommendation]}
        {overridden && <div className="small muted">Changed by the clinician from the model's suggestion.</div>}
      </div>

      <p className="muted small">
        Model {result.model.version}
        {result.model.is_placeholder ? " (development)" : ""} · {new Date(result.created_at).toLocaleString()}
      </p>
    </section>
  );
}

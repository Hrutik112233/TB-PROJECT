import { useState } from "react";
import { api, ApiError } from "../lib/api";
import { RECOMMENDATION_LABEL, REFERRAL_LABEL, TEST_TYPE_LABEL } from "../lib/labels";
import type { Recommendation, ReferralView, ReviewView, TestType } from "../lib/types";

interface ReferralProps {
  encounterId: string;
  referral: ReferralView | null;
  canEdit: boolean;
  onChanged: () => void;
}

export function ReferralPanel({ encounterId, referral, canEdit, onChanged }: ReferralProps) {
  const [testType, setTestType] = useState<TestType>("genexpert");
  const [other, setOther] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(body: Record<string, unknown>) {
    setBusy(true);
    setError(null);
    try {
      await api(`/encounters/${encounterId}/referrals`, { method: "POST", json: body });
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update the referral.");
    } finally {
      setBusy(false);
    }
  }

  const status = referral?.status ?? null;

  return (
    <section aria-labelledby="referral-heading" className="card">
      <h2 id="referral-heading" style={{ marginTop: 0 }}>Referral</h2>
      <p>Status: <strong>{status ? REFERRAL_LABEL[status] : "Not needed"}</strong></p>
      {referral?.test_type && (
        <p className="small">
          Test: {TEST_TYPE_LABEL[referral.test_type]}
          {referral.test_type === "other" && referral.test_type_other ? ` (${referral.test_type_other})` : ""}
        </p>
      )}

      {canEdit && status === "recommended" && (
        <div className="stack">
          <fieldset>
            <legend>Which test was ordered?</legend>
            <div className="radio-row">
              {(Object.keys(TEST_TYPE_LABEL) as TestType[]).map((t) => (
                <label key={t}>
                  <input type="radio" name="test-type" checked={testType === t} onChange={() => setTestType(t)} />
                  {TEST_TYPE_LABEL[t]}
                </label>
              ))}
            </div>
          </fieldset>
          {testType === "other" && (
            <label>
              <span>Name of the test</span>
              <input value={other} onChange={(e) => setOther(e.target.value)} maxLength={200} />
            </label>
          )}
          <div className="row">
            <button
              type="button"
              disabled={busy || (testType === "other" && !other.trim())}
              onClick={() => void send({ status: "referred", test_type: testType, test_type_other: testType === "other" ? other.trim() : undefined })}
            >
              Mark as referred
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void send({ status: "declined" })}>
              Patient declined
            </button>
          </div>
        </div>
      )}

      {canEdit && status === "referred" && (
        <button type="button" disabled={busy} onClick={() => void send({ status: "completed" })}>
          Mark test as completed
        </button>
      )}

      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}

interface ReviewProps {
  encounterId: string;
  modelRecommendation: Recommendation;
  review: ReviewView | null;
  onChanged: () => void;
}

const RECOMMENDATIONS = Object.keys(RECOMMENDATION_LABEL) as Recommendation[];

export function ReviewPanel({ encounterId, modelRecommendation, review, onChanged }: ReviewProps) {
  const [override, setOverride] = useState(false);
  const [newRec, setNewRec] = useState<Recommendation>(
    modelRecommendation === "REFER_CONFIRMATORY" ? "NO_REFERRAL" : "REFER_CONFIRMATORY",
  );
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(decision: "CONFIRM" | "OVERRIDE") {
    setBusy(true);
    setError(null);
    try {
      await api(`/encounters/${encounterId}/reviews`, {
        method: "POST",
        json: decision === "CONFIRM"
          ? { decision }
          : { decision, new_recommendation: newRec, note: note.trim() },
      });
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the review.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="review-heading" className="card">
      <h2 id="review-heading" style={{ marginTop: 0 }}>Clinician review</h2>
      {review ? (
        <div className="small">
          <p>
            <strong>{review.decision === "CONFIRM" ? "Confirmed" : "Changed"}</strong> on{" "}
            {new Date(review.created_at).toLocaleString()}.
          </p>
          {review.note && <p>Note: {review.note}</p>}
        </div>
      ) : (
        <>
          <p className="small muted">The model suggests: {RECOMMENDATION_LABEL[modelRecommendation]}</p>
          {!override ? (
            <div className="row">
              <button type="button" disabled={busy} onClick={() => void submit("CONFIRM")}>Confirm this recommendation</button>
              <button type="button" className="secondary" onClick={() => setOverride(true)}>Change it</button>
            </div>
          ) : (
            <div className="stack">
              <label>
                <span>New recommendation</span>
                <select value={newRec} onChange={(e) => setNewRec(e.target.value as Recommendation)}>
                  {RECOMMENDATIONS.filter((r) => r !== modelRecommendation).map((r) => (
                    <option key={r} value={r}>{RECOMMENDATION_LABEL[r]}</option>
                  ))}
                </select>
              </label>
              <label>
                <span>Reason (required)</span>
                <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} />
              </label>
              <div className="row">
                <button type="button" disabled={busy || !note.trim()} onClick={() => void submit("OVERRIDE")}>Save change</button>
                <button type="button" className="secondary" onClick={() => setOverride(false)}>Cancel</button>
              </div>
            </div>
          )}
          {error && <p className="error" role="alert">{error}</p>}
        </>
      )}
    </section>
  );
}

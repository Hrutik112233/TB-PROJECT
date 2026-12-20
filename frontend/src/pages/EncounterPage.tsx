import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AudioPanel } from "../components/AudioPanel";
import { ResultView } from "../components/ResultView";
import { ReferralPanel, ReviewPanel } from "../components/WorkflowPanels";
import { SymptomForm } from "../components/SymptomForm";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { REFERRAL_LABEL, STATUS_LABEL } from "../lib/labels";
import type { EncounterDetail, Recording } from "../lib/types";

const MIN_USABLE = 3;
const MAX_RECORDINGS = 5;
const IN_FLIGHT = ["submitted", "queued", "processing"];

export function EncounterPage() {
  const { id = "" } = useParams();
  const { user } = useAuth();
  const [detail, setDetail] = useState<EncounterDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const reload = useCallback(async () => {
    try {
      setDetail(await api<EncounterDetail>(`/encounters/${id}`));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load this case.");
    }
  }, [id]);

  useEffect(() => {
    void reload();
  }, [reload]);

  // Poll while the worker is running (SPEC §7.1 step 6).
  const status = detail?.status;
  useEffect(() => {
    if (!status || !IN_FLIGHT.includes(status)) return;
    const timer = window.setInterval(() => void reload(), 2000);
    return () => window.clearInterval(timer);
  }, [status, reload]);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!detail || !user) return <p className="muted">Loading…</p>;

  const isWorker = user.role === "health_worker";
  const isClinician = user.role === "clinician";
  const isAdmin = user.role === "admin";
  const recordings: Recording[] = (detail.recordings ?? []).filter((r) => !r.purged);
  const usable = recordings.filter((r) => r.quality_status === "passed").length;
  const symptomsComplete = detail.symptoms?.complete ?? false;
  const canSubmit = isWorker && detail.status === "draft" && usable >= MIN_USABLE && symptomsComplete;

  async function submit() {
    setSubmitting(true);
    setSubmitError(null);
    try {
      await api(`/encounters/${id}/submit`, { method: "POST" });
      await reload();
    } catch (err) {
      setSubmitError(err instanceof ApiError ? err.message : "Could not submit. Try again.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <p className="small"><Link to="/encounters">← All cases</Link></p>
      <div className="row between">
        <h1>{isWorker || isClinician || isAdmin ? `Patient ${detail.patient_pseudo_id}` : "Case"}</h1>
        <span className="pill">{STATUS_LABEL[detail.status]}</span>
      </div>
      <p className="muted small">
        {detail.encounter_date} · Age {detail.age_years} · {detail.sex}
        {detail.referral && ` · Referral: ${REFERRAL_LABEL[detail.referral.status]}`}
      </p>

      {isWorker && detail.status === "draft" && (
        <>
          <ol className="steps" aria-label="Screening steps">
            <li aria-current={step === 1 ? "step" : undefined} className={usable >= MIN_USABLE ? "done" : undefined}>
              <button type="button" className="secondary small-btn" onClick={() => setStep(1)}>1. Cough</button>
            </li>
            <li aria-current={step === 2 ? "step" : undefined} className={symptomsComplete ? "done" : undefined}>
              <button type="button" className="secondary small-btn" onClick={() => setStep(2)}>2. Symptoms</button>
            </li>
            <li aria-current={step === 3 ? "step" : undefined}>
              <button type="button" className="secondary small-btn" onClick={() => setStep(3)}>3. Submit</button>
            </li>
          </ol>

          {detail.last_error === "INSUFFICIENT_USABLE_AUDIO" && (
            <p className="error" role="alert">
              Not enough usable cough recordings. Record {MIN_USABLE} good coughs and submit again.
            </p>
          )}

          {step === 1 && (
            <AudioPanel
              encounterId={id}
              recordings={recordings}
              minUsable={MIN_USABLE}
              maxRecordings={MAX_RECORDINGS}
              onChanged={() => void reload()}
            />
          )}
          {step === 2 && <SymptomForm encounterId={id} locked={false} onSaved={() => void reload()} />}
          {step === 3 && (
            <section aria-labelledby="submit-heading">
              <h2 id="submit-heading">Submit for screening</h2>
              <ul className="small">
                <li>{usable >= MIN_USABLE ? "✓" : "✗"} At least {MIN_USABLE} usable cough recordings ({usable} so far)</li>
                <li>{symptomsComplete ? "✓" : "✗"} All symptom questions answered</li>
              </ul>
              {submitError && <p className="error" role="alert">{submitError}</p>}
              <button type="button" onClick={() => void submit()} disabled={!canSubmit || submitting}>
                {submitting ? "Submitting…" : "Submit screening"}
              </button>
              <p className="muted small">Once submitted, recordings and answers are locked.</p>
            </section>
          )}
        </>
      )}

      {IN_FLIGHT.includes(detail.status) && (
        <div className="card" role="status" aria-live="polite">
          <strong>{detail.status === "queued" ? "The analysis service is busy." : "Analysing…"}</strong>
          <p className="muted small">
            {detail.status === "queued"
              ? "Your screening is saved and will be processed automatically. You can leave this page."
              : "This usually takes a few seconds."}
          </p>
        </div>
      )}

      {detail.status === "failed" && (
        <p className="error" role="alert">
          This screening could not be processed. Tell your supervisor. The data is saved.
          {isClinician && detail.last_error && <span className="small"><br />Detail: {detail.last_error}</span>}
        </p>
      )}

      {detail.status === "complete" && detail.result && !isAdmin && (
        <ResultView result={detail.result} />
      )}

      {detail.status === "complete" && detail.referral && (isWorker || isClinician) && (
        <ReferralPanel
          encounterId={id}
          referral={detail.referral}
          canEdit={isWorker || isClinician}
          onChanged={() => void reload()}
        />
      )}

      {isClinician && detail.status === "complete" && detail.result && (
        <>
          <ReviewPanel
            encounterId={id}
            modelRecommendation={detail.result.recommendation}
            review={detail.review}
            onChanged={() => void reload()}
          />
          <RecordingList recordings={recordings} />
        </>
      )}

      {isAdmin && (
        <p className="muted small">Site administrators see case status and referral progress only. Clinical details are shown to clinicians.</p>
      )}
    </>
  );
}

function RecordingList({ recordings }: { recordings: Recording[] }) {
  return (
    <section aria-labelledby="clips-heading" className="card">
      <h2 id="clips-heading" style={{ marginTop: 0 }}>Cough recordings</h2>
      {recordings.length === 0 && <p className="muted">No recordings kept.</p>}
      <ul className="list">
        {recordings.map((r) => (
          <li key={r.id}>
            <AudioClip recording={r} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function AudioClip({ recording }: { recording: Recording }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url);
  }, [url]);

  async function load() {
    try {
      const blob = await api<Blob>(`/recordings/${recording.id}/audio`, { raw: true });
      setUrl(URL.createObjectURL(blob));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not play this clip.");
    }
  }

  return (
    <div className="stack">
      <div className="row between">
        <span>
          Clip {recording.seq}{" "}
          <span className={recording.quality_status === "passed" ? "cat-LOW" : "cat-HIGH"}>
            {recording.quality_status === "passed" ? "✓ Good" : "✗ Not usable"}
          </span>
        </span>
        {!url && <button type="button" className="secondary small-btn" onClick={() => void load()}>Play</button>}
      </div>
      {url && <audio controls src={url} preload="none" style={{ width: "100%" }} />}
      {error && <p className="error">{error}</p>}
    </div>
  );
}

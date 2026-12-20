import { Link, useParams } from "react-router-dom";
import { CaptureWizard } from "../components/encounter/CaptureWizard";
import { ProcessingTracker } from "../components/encounter/ProcessingTracker";
import { RecordingList } from "../components/encounter/RecordingList";
import { ResultView } from "../components/ResultView";
import { ReferralPanel, ReviewPanel } from "../components/WorkflowPanels";
import { useEncounter } from "../hooks/useEncounter";
import { useAuth } from "../lib/auth";
import { REFERRAL_LABEL, STATUS_LABEL } from "../lib/labels";
import { canCaptureAudio, canManageReferral, canReview, canSeeClinicalDetail, isInFlight } from "../lib/policy";
import type { Recording } from "../lib/types";

export function EncounterPage() {
  const { id = "" } = useParams();
  const { user } = useAuth();
  const { detail, error, reload } = useEncounter(id);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!detail || !user) return <p className="muted">Loading…</p>;

  const role = user.role;
  const recordings: Recording[] = (detail.recordings ?? []).filter((r) => !r.purged);
  const result = detail.status === "complete" ? detail.result : null;

  return (
    <>
      <p className="small"><Link to="/encounters">← All cases</Link></p>
      <div className="row between">
        <h1>{canSeeClinicalDetail(role) || role === "admin" ? `Patient ${detail.patient_pseudo_id}` : "Case"}</h1>
        <span className="pill">{STATUS_LABEL[detail.status]}</span>
      </div>
      <p className="muted small">
        {detail.encounter_date} · Age {detail.age_years} · {detail.sex}
        {detail.referral && ` · Referral: ${REFERRAL_LABEL[detail.referral.status]}`}
      </p>

      {canCaptureAudio(role, detail.status) && (
        <CaptureWizard
          encounter={detail}
          recordings={recordings}
          onChanged={() => void reload()}
          onSubmitted={() => void reload()}
        />
      )}

      {isInFlight(detail.status) && <ProcessingTracker status={detail.status} />}

      {detail.status === "failed" && (
        <p className="error" role="alert">
          This screening could not be processed. Tell your supervisor. The data is saved.
          {role === "clinician" && detail.last_error && <span className="small"><br />Detail: {detail.last_error}</span>}
        </p>
      )}

      {result && canSeeClinicalDetail(role) && (
        <div className="fade-in-up">
          <ResultView result={result} />
        </div>
      )}

      {result && detail.referral !== null && canManageReferral(role) && (
        <ReferralPanel encounterId={id} referral={detail.referral} canEdit onChanged={() => void reload()} />
      )}

      {result && canReview(role) && (
        <>
          <ReviewPanel
            encounterId={id}
            modelRecommendation={result.recommendation}
            review={detail.review}
            onChanged={() => void reload()}
          />
          <RecordingList recordings={recordings} />
        </>
      )}

      {role === "admin" && (
        <p className="muted small">
          Site administrators see case status and referral progress only. Clinical details are shown to clinicians.
        </p>
      )}
    </>
  );
}

// Plain-language labels (PRD NFR-5: low-literacy-friendly). Staff-facing wording is
// subject to supervisor review (SPEC open item 8).
import type { ConfidenceBand, EncounterStatus, Recommendation, ReferralStatus, RiskCategory, Role, TestType } from "./types";

export const ROLE_LABEL: Record<Role, string> = {
  health_worker: "Health worker",
  clinician: "Clinician",
  admin: "Site administrator",
  researcher: "Researcher",
};

export const CATEGORY_LABEL: Record<RiskCategory, string> = {
  LOW: "Low risk",
  ELEVATED: "Elevated risk",
  HIGH: "High risk",
  UNCERTAIN: "Uncertain: needs review",
};

export const RECOMMENDATION_LABEL: Record<Recommendation, string> = {
  NO_REFERRAL: "No referral needed from this screening",
  REFER_CONFIRMATORY: "Refer for confirmatory testing",
  REVIEW_REQUIRED: "A clinician must review before deciding",
};

export const CONFIDENCE_REASON_LABEL: Record<string, string> = {
  near_threshold: "The score is close to the decision line",
  branches_disagree: "The cough and symptom results point in different directions",
  audio_branch_absent: "The cough analysis is not available for this result",
  few_usable_recordings: "Fewer usable cough recordings than recommended",
};

export const QUALITY_REASON_LABEL: Record<string, string> = {
  TOO_SHORT: "The recording is too short",
  MOSTLY_SILENT: "The recording is almost silent",
  CLIPPED: "The recording is distorted (too loud)",
  TOO_NOISY: "There is too much background noise",
  NO_COUGH_DETECTED: "No cough sound was found",
  UNREADABLE_AUDIO: "The file could not be read as audio",
};

export const QUALITY_HINT: Record<string, string> = {
  TOO_SHORT: "Record a little longer.",
  MOSTLY_SILENT: "Move closer to the patient and try again.",
  CLIPPED: "Move the phone further away and try again.",
  TOO_NOISY: "Move to a quieter place and try again.",
  NO_COUGH_DETECTED: "Ask the patient to cough clearly near the microphone.",
  UNREADABLE_AUDIO: "Try recording again, or upload a WAV file.",
};

export const STATUS_LABEL: Record<EncounterStatus, string> = {
  draft: "Draft",
  submitted: "Submitted",
  queued: "Waiting to be processed",
  processing: "Processing",
  complete: "Complete",
  failed: "Failed: contact your supervisor",
};

export const REFERRAL_LABEL: Record<ReferralStatus, string> = {
  recommended: "Recommended",
  referred: "Referred",
  completed: "Completed",
  declined: "Declined",
};

export const TEST_TYPE_LABEL: Record<TestType, string> = {
  sputum_smear: "Sputum smear",
  genexpert: "GeneXpert",
  chest_xray: "Chest X-ray",
  other: "Other",
};

export const CONFIDENCE_LABEL: Record<ConfidenceBand, string> = {
  HIGH: "High confidence",
  LOW: "Low confidence",
};

export function strengthLabel(strength: "strong" | "moderate" | "weak"): string {
  return { strong: "Strong influence", moderate: "Moderate influence", weak: "Small influence" }[strength];
}

export function formatSeconds(seconds: number | null): string {
  if (seconds === null) return "n/a";
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  return `${(seconds / 60).toFixed(1)} min`;
}

export function formatRate(rate: number | null): string {
  return rate === null ? "n/a" : `${Math.round(rate * 1000) / 10}%`;
}

const FACTOR_UNITS: Record<string, string> = {
  cough_duration_weeks: "weeks",
  fever_duration_days: "days",
};

export function factorValue(feature: string, value: string): string {
  const unit = FACTOR_UNITS[feature];
  return unit && /^\d+(\.\d+)?$/.test(value) ? `${value} ${unit}` : value;
}

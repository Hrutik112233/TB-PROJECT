export type Role = "health_worker" | "clinician" | "admin" | "researcher";
export type RiskCategory = "LOW" | "ELEVATED" | "HIGH" | "UNCERTAIN";
export type ConfidenceBand = "HIGH" | "LOW";
export type Recommendation = "NO_REFERRAL" | "REFER_CONFIRMATORY" | "REVIEW_REQUIRED";
export type EncounterStatus = "draft" | "submitted" | "queued" | "processing" | "complete" | "failed";
export type ReferralStatus = "recommended" | "referred" | "completed" | "declined";
export type TestType = "sputum_smear" | "genexpert" | "chest_xray" | "other";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  site_id: string | null;
  active: boolean;
}

export interface Encounter {
  id: string;
  site_id: string;
  patient_pseudo_id: string;
  age_years: number;
  sex: string;
  encounter_date: string;
  status: EncounterStatus;
  last_error: string | null;
  latest_result_id: string | null;
  created_at: string;
}

export interface ListItem extends Encounter {
  risk_category: RiskCategory | null;
  confidence_band: ConfidenceBand | null;
  referral_status: ReferralStatus | null;
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface QualityInfo {
  passed?: boolean;
  reasons?: string[];
  duration_s?: number;
  segments_detected?: number;
}

export interface Recording {
  id: string;
  seq: number;
  source: string;
  size_bytes: number;
  quality_status: "pending" | "passed" | "failed";
  quality: QualityInfo | null;
  purged: boolean;
}

export interface Factor {
  source: "audio" | "symptoms" | "fusion";
  feature: string;
  label: string;
  direction: "increases_risk" | "decreases_risk";
  strength: "strong" | "moderate" | "weak";
  value: string;
}

export interface ResultView {
  id: string;
  risk_probability: number;
  risk_score: number;
  risk_category: RiskCategory;
  confidence_band: ConfidenceBand;
  confidence_reasons: string[];
  factors: Factor[];
  recommendation: Recommendation;
  effective_recommendation?: Recommendation;
  model: { version: string; is_placeholder: boolean; artifact_hash: string };
  disclaimer: string;
  created_at: string;
  review?: ReviewView | null;
}

export interface ReferralView {
  id: string;
  status: ReferralStatus;
  test_type: TestType | null;
  test_type_other: string | null;
  referred_at: string | null;
  completed_at: string | null;
}

export interface ReviewView {
  id: string;
  decision: "CONFIRM" | "OVERRIDE";
  original_recommendation: Recommendation;
  new_recommendation: Recommendation | null;
  note: string | null;
  created_at: string;
}

export interface EncounterDetail extends Encounter {
  referral: ReferralView | null;
  review: ReviewView | null;
  recordings?: Recording[];
  symptoms?: { answers: Record<string, unknown>; complete: boolean } | null;
  result?: ResultView | null;
}

export interface SymptomField {
  key: string;
  kind: "number" | "bool";
  label: string;
  min?: number;
  max?: number;
  applies_when?: Record<string, unknown>;
}

export interface SymptomsResponse {
  schema_version: string;
  fields: SymptomField[];
  answers: Record<string, unknown>;
  complete: boolean;
}

export interface DashboardMetrics {
  scope: string;
  encounters_created: number;
  encounters_submitted: number;
  encounters_complete: number;
  encounters_failed: number;
  risk_categories: Record<string, number>;
  flagged_uncertain_rate: number | null;
  referral_rate: number | null;
  referral_completion_rate: number | null;
  median_seconds_to_result: number | null;
  p95_seconds_to_result: number | null;
  active_health_workers: number;
}

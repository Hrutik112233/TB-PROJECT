// Every encounter-related endpoint the UI uses, in one typed place.
import { api } from "../lib/api";
import { toQuery } from "../lib/query";
import type {
  Encounter,
  EncounterDetail,
  ListItem,
  Page,
  Recording,
  Recommendation,
  ReferralStatus,
  ReviewView,
  SymptomsResponse,
  TestType,
} from "../lib/types";

// Empty string means "no filter", which keeps form inputs controlled.
export interface EncounterFilters {
  status: string;
  risk_category: string;
  referral_status: string;
  from: string;
  to: string;
}

export interface NewEncounter {
  patient_pseudo_id: string;
  age_years: number;
  sex: string;
  encounter_date?: string;
}

export const listEncounters = (filters: EncounterFilters, cursor: string | null) =>
  api<Page<ListItem>>(`/encounters${toQuery({ ...filters, cursor })}`);

export const getEncounter = (id: string) => api<EncounterDetail>(`/encounters/${id}`);

export const createEncounter = (body: NewEncounter) =>
  api<Encounter>("/encounters", { method: "POST", json: body });

export const submitEncounter = (id: string) => api<Encounter>(`/encounters/${id}/submit`, { method: "POST" });

export const getSymptoms = (id: string) => api<SymptomsResponse>(`/encounters/${id}/symptoms`);

export const saveSymptoms = (id: string, answers: Record<string, unknown>) =>
  api<{ answers: Record<string, unknown>; complete: boolean }>(`/encounters/${id}/symptoms`, {
    method: "PUT",
    json: { answers },
  });

export const uploadRecording = (id: string, blob: Blob, filename: string, source: "browser" | "upload") => {
  const form = new FormData();
  form.append("file", blob, filename);
  form.append("source", source);
  return api<Recording>(`/encounters/${id}/recordings`, { method: "POST", form });
};

export const deleteRecording = (recordingId: string) => api<void>(`/recordings/${recordingId}`, { method: "DELETE" });

export const fetchAudio = (recordingId: string) =>
  api<Blob>(`/recordings/${recordingId}/audio`, { raw: true });

export const saveReferral = (
  id: string,
  body: { status: ReferralStatus; test_type?: TestType; test_type_other?: string },
) => api(`/encounters/${id}/referrals`, { method: "POST", json: body });

export const saveReview = (
  id: string,
  body: { decision: "CONFIRM" | "OVERRIDE"; new_recommendation?: Recommendation; note?: string },
) => api<ReviewView>(`/encounters/${id}/reviews`, { method: "POST", json: body });

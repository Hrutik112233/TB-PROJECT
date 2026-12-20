// What each role may do with an encounter in each state (SPEC §3, §6.1).
// Pure functions: no React, no I/O. Components ask these questions instead of
// comparing role strings themselves, so the rules live in one place.
import type { EncounterStatus, Role } from "./types";

export const MIN_USABLE_RECORDINGS = 3;
export const MAX_RECORDINGS = 5;

const IN_FLIGHT: readonly EncounterStatus[] = ["submitted", "queued", "processing"];

export const isInFlight = (status: EncounterStatus): boolean => IN_FLIGHT.includes(status);

export const canCreateEncounter = (role: Role): boolean => role === "health_worker" || role === "admin";

export const canCaptureAudio = (role: Role, status: EncounterStatus): boolean =>
  role === "health_worker" && status === "draft";

export const canSubmit = (input: {
  role: Role;
  status: EncounterStatus;
  usableRecordings: number;
  symptomsComplete: boolean;
}): boolean =>
  canCaptureAudio(input.role, input.status) &&
  input.usableRecordings >= MIN_USABLE_RECORDINGS &&
  input.symptomsComplete;

export const canSeeClinicalDetail = (role: Role): boolean => role === "health_worker" || role === "clinician";

export const canPlayAudio = (role: Role): boolean => role === "health_worker" || role === "clinician";

export const canManageReferral = (role: Role): boolean => role === "health_worker" || role === "clinician";

export const canReview = (role: Role): boolean => role === "clinician";

export const canSeeDashboard = (role: Role): boolean => role === "admin" || role === "researcher";

export const canManageUsers = (role: Role): boolean => role === "admin";

export const isDeidentifiedView = (role: Role): boolean => role === "researcher";

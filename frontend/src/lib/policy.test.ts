import { describe, expect, it } from "vitest";
import {
  canCaptureAudio,
  canCreateEncounter,
  canManageReferral,
  canPlayAudio,
  canReview,
  canSeeClinicalDetail,
  canSubmit,
  isDeidentifiedView,
  isInFlight,
} from "./policy";

describe("encounter policy", () => {
  it("lets only health workers capture audio, and only while a draft", () => {
    expect(canCaptureAudio("health_worker", "draft")).toBe(true);
    expect(canCaptureAudio("health_worker", "complete")).toBe(false);
    expect(canCaptureAudio("clinician", "draft")).toBe(false);
  });

  it("requires enough usable audio and complete symptoms before submission", () => {
    const base = { role: "health_worker" as const, status: "draft" as const };
    expect(canSubmit({ ...base, usableRecordings: 3, symptomsComplete: true })).toBe(true);
    expect(canSubmit({ ...base, usableRecordings: 2, symptomsComplete: true })).toBe(false);
    expect(canSubmit({ ...base, usableRecordings: 5, symptomsComplete: false })).toBe(false);
  });

  it("keeps clinical detail away from admins and researchers", () => {
    expect(canSeeClinicalDetail("admin")).toBe(false);
    expect(canSeeClinicalDetail("researcher")).toBe(false);
    expect(canSeeClinicalDetail("clinician")).toBe(true);
  });

  it("gives review to clinicians only", () => {
    expect(canReview("clinician")).toBe(true);
    expect(canReview("health_worker")).toBe(false);
  });

  it("lets health workers and clinicians manage referrals and play audio", () => {
    expect(canManageReferral("health_worker")).toBe(true);
    expect(canManageReferral("admin")).toBe(false);
    expect(canPlayAudio("clinician")).toBe(true);
    expect(canPlayAudio("admin")).toBe(false);
  });

  it("creates encounters as health worker or admin", () => {
    expect(canCreateEncounter("health_worker")).toBe(true);
    expect(canCreateEncounter("admin")).toBe(true);
    expect(canCreateEncounter("clinician")).toBe(false);
  });

  it("shows researchers de-identified data only", () => {
    expect(isDeidentifiedView("researcher")).toBe(true);
    expect(isDeidentifiedView("admin")).toBe(false);
  });

  it("treats submitted, queued and processing as in flight", () => {
    expect(isInFlight("queued")).toBe(true);
    expect(isInFlight("draft")).toBe(false);
    expect(isInFlight("complete")).toBe(false);
  });
});

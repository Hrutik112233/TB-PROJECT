import { describe, expect, it } from "vitest";
import { CATEGORY_LABEL, QUALITY_REASON_LABEL, factorValue, formatRate, formatSeconds } from "./labels";

describe("labels", () => {
  it("never shows UNCERTAIN as a diagnosis-style category", () => {
    expect(CATEGORY_LABEL.UNCERTAIN).toMatch(/review/i);
  });

  it("has a plain-language label for every quality reason the ML service can return", () => {
    for (const code of ["TOO_SHORT", "MOSTLY_SILENT", "CLIPPED", "TOO_NOISY", "NO_COUGH_DETECTED", "UNREADABLE_AUDIO"]) {
      expect(QUALITY_REASON_LABEL[code]).toBeTruthy();
    }
  });

  it("formats rates and durations for the dashboard", () => {
    expect(formatRate(null)).toBe("n/a");
    expect(formatRate(0.1234)).toBe("12.3%");
    expect(formatSeconds(null)).toBe("n/a");
    expect(formatSeconds(12.34)).toBe("12.3 s");
    expect(formatSeconds(150)).toBe("2.5 min");
  });
});

describe("factorValue", () => {
  it("adds units to numeric symptom values", () => {
    expect(factorValue("cough_duration_weeks", "6")).toBe("6 weeks");
    expect(factorValue("fever_duration_days", "9")).toBe("9 days");
  });

  it("leaves yes/no and unknown features as they are", () => {
    expect(factorValue("night_sweats", "yes")).toBe("yes");
    expect(factorValue("cough_sound_pattern", "3 cough segments analysed")).toBe("3 cough segments analysed");
  });
});

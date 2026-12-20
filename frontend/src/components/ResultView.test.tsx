import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ResultView } from "./ResultView";
import type { ResultView as Result } from "../lib/types";

const base: Result = {
  id: "r1",
  risk_probability: 0.8,
  risk_score: 80,
  risk_category: "HIGH",
  confidence_band: "HIGH",
  confidence_reasons: [],
  factors: [{
    source: "symptoms", feature: "night_sweats", label: "Night sweats",
    direction: "increases_risk", strength: "strong", value: "yes",
  }],
  recommendation: "REFER_CONFIRMATORY",
  model: { version: "1.0.0", is_placeholder: false, artifact_hash: "sha256:x" },
  disclaimer: "Screening support only. This result does not diagnose tuberculosis.",
  created_at: "2026-12-20T10:00:00Z",
};

describe("ResultView", () => {
  it("always shows the screening-support disclaimer", () => {
    render(<ResultView result={base} />);
    expect(screen.getByText(/does not diagnose tuberculosis/i)).toBeInTheDocument();
  });

  it("shows low-confidence results as uncertain with the reasons, not as a category", () => {
    render(<ResultView result={{
      ...base,
      risk_category: "UNCERTAIN",
      confidence_band: "LOW",
      confidence_reasons: ["audio_branch_absent"],
      recommendation: "REVIEW_REQUIRED",
    }} />);
    expect(screen.getByText("Why this result is uncertain:")).toBeInTheDocument();
    expect(screen.getByText(/cough analysis is not available/i)).toBeInTheDocument();
  });

  it("names the factors in plain language with direction and strength", () => {
    render(<ResultView result={base} />);
    expect(screen.getByText("Night sweats")).toBeInTheDocument();
    expect(screen.getByText(/raises concern/)).toBeInTheDocument();
    expect(screen.getByText(/strong influence/)).toBeInTheDocument();
  });

  it("flags development model output prominently", () => {
    render(<ResultView result={{ ...base, model: { version: "0.0.0", is_placeholder: true, artifact_hash: "x" } }} />);
    expect(screen.getByRole("alert")).toHaveTextContent(/DEVELOPMENT MODEL/);
  });

  it("uses the clinician's effective recommendation when it was overridden", () => {
    render(<ResultView result={{ ...base, recommendation: "NO_REFERRAL", effective_recommendation: "REFER_CONFIRMATORY" }} />);
    expect(screen.getByText(/Refer for confirmatory testing/)).toBeInTheDocument();
    expect(screen.getByText(/Changed by the clinician/)).toBeInTheDocument();
  });
});

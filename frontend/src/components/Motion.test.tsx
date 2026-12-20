import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LevelMeter, RiskBars } from "./Motion";
import { rmsLevel } from "../lib/wav";

describe("rmsLevel", () => {
  it("is zero for silence and rises with loudness", () => {
    expect(rmsLevel(new Float32Array(100))).toBe(0);
    const quiet = rmsLevel(new Float32Array(100).fill(0.01));
    const loud = rmsLevel(new Float32Array(100).fill(0.2));
    expect(loud).toBeGreaterThan(quiet);
  });

  it("never exceeds 1 for clipped input", () => {
    expect(rmsLevel(new Float32Array(10).fill(1))).toBe(1);
  });
});

describe("LevelMeter", () => {
  it("clamps out-of-range levels to the 0 to 100 range", () => {
    render(<LevelMeter level={3} />);
    expect(screen.getByRole("meter")).toHaveAttribute("aria-valuenow", "100");
  });
});

describe("RiskBars", () => {
  it("sizes each bar by its share of the total", () => {
    const { container } = render(<RiskBars counts={{ LOW: 3, HIGH: 1 }} />);
    const widths = Array.from(container.querySelectorAll(".bars__fill")).map((el) => (el as HTMLElement).style.width);
    // Order follows the category labels: LOW, ELEVATED, HIGH, UNCERTAIN.
    expect(widths).toEqual(["75%", "0%", "25%", "0%"]);
  });

  it("shows zero-width bars when there is no data", () => {
    const { container } = render(<RiskBars counts={{}} />);
    const widths = Array.from(container.querySelectorAll(".bars__fill")).map((el) => (el as HTMLElement).style.width);
    expect(widths.every((w) => w === "0%")).toBe(true);
  });
});

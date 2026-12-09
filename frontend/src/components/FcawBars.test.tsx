import { render, screen } from "@testing-library/react";
import { FcawBars } from "./FcawBars";

test("FcawBars renders contributions in descending order with tier, label and overrides", () => {
  render(<FcawBars title="Closure risk" result={{
    function: "closure_risk", score: 0.68, tier: "High", label: "recommendation", withheld_signals: 1,
    contributions: { closure_speed_vs_norm: 0.15, evidence_match: 0.3, geo_time_consistency: 0.15, citizen_signal: 0.08 },
    policy_overrides: ["RULE-1: sensitive -> human review"] }} />);
  const rows = screen.getAllByTestId("fcaw-row").map((r) => r.getAttribute("data-signal"));
  expect(rows[0]).toBe("evidence_match");
  expect(rows[rows.length - 1]).toBe("citizen_signal");
  expect(screen.getByText("High")).toBeInTheDocument();
  expect(screen.getByText(/recommendation/i)).toBeInTheDocument();
  expect(screen.getByText(/RULE-1/)).toBeInTheDocument();
  expect(screen.getByText(/1 internal signal withheld/)).toBeInTheDocument();
});

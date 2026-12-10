import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { DecisionCore } from "./DecisionCore";

afterEach(() => vi.restoreAllMocks());

test("DecisionCore renders formula, 6 stacked bars, illustrative/calibrated toggle, and case signal cache", async () => {
  const fetchMock = vi.fn(async (url: string) => {
    if (url.endsWith("/api/admin/fcaw/overview")) {
      return new Response(JSON.stringify({
        formula: "S_f = sum(w_{f,i} * x_i), sum(w_{f,i}) = 1",
        tiers: { medium: 0.35, high: 0.6, critical: 0.8 },
        active_profile: "config/fcaw_profiles.yaml",
        functions: ["duplicate", "priority", "delay_risk", "closure_risk", "routing_confidence", "root_cause"],
        illustrative: {
          duplicate: { semantic: 0.45, geo: 0.35, time: 0.2 },
          priority: { severity: 0.35, affected_citizens: 0.3, vulnerable_site: 0.2, days_open: 0.15 },
          delay_risk: { dept_delay_history: 0.3, current_workload: 0.25, complexity: 0.2, sla_remaining: 0.15, similar_cases: 0.1 },
          closure_risk: { evidence_match: 0.3, citizen_signal: 0.25, geo_time_consistency: 0.15, officer_reliability: 0.15, closure_speed_vs_norm: 0.15 },
          routing_confidence: { classifier_conf: 0.34, auditor_agreement: 0.33, precedent_agreement: 0.33 },
          root_cause: { affected_citizens: 0.25, recurrence: 0.25, severity: 0.25, departments_involved: 0.25 },
        },
        calibrated: {
          duplicate: { semantic: 0.4375, geo: 0.3112, time: 0.2513 },
          priority: { severity: 0.35, affected_citizens: 0.3, vulnerable_site: 0.2, days_open: 0.15 },
          delay_risk: { dept_delay_history: 0.3201, current_workload: 0.25, complexity: 0.0543, sla_remaining: 0.15, similar_cases: 0.2256 },
          closure_risk: { evidence_match: 0.3, citizen_signal: 0.25, geo_time_consistency: 0.15, officer_reliability: 0.15, closure_speed_vs_norm: 0.15 },
          routing_confidence: { classifier_conf: 0.34, auditor_agreement: 0.33, precedent_agreement: 0.33 },
          root_cause: { affected_citizens: 0.25, recurrence: 0.25, severity: 0.25, departments_involved: 0.25 },
        },
        calibration_metrics: [
          { function: "delay_risk", train_test: "529 / 270", positives: 627, auc_before: 0.6334, auc_after: 0.6332, brier_before: 0.5381, brier_after: 0.3773, status: "adopted" },
          { function: "closure_risk", train_test: "260 / 111", positives: 124, auc_before: 0.453, auc_after: 0.4734, brier_before: 0.2882, brier_after: 0.2839, status: "rejected" },
        ],
        auditor_calibration: { n_correct: 909, n_wrong: 12 },
        label: "recommendation",
      }), { status: 200 });
    }
    if (url.endsWith("/api/grievances")) {
      return new Response(JSON.stringify([
        { grievance_id: "NS-000001", status: "ASSIGNED", priority: "HIGH", taluka: "Nanded" },
      ]), { status: 200 });
    }
    if (url.includes("/api/admin/fcaw/case/NS-000001")) {
      const cal = url.includes("profile=calibrated");
      return new Response(JSON.stringify({
        grievance_id: "NS-000001",
        profile: cal ? "calibrated" : "illustrative",
        signals_cache: { severity: 0.75, affected_citizens: 0.45 },
        missing_signals: ["similar_cases"],
        withheld_signals: 1,
        duplicate_partner: null,
        functions: {
          duplicate: { function: "duplicate", signals: {}, weights: { semantic: 0.45, geo: 0.35, time: 0.2 }, contributions: {}, score: null, tier: null, policy_overrides: [], dropped_signals: ["semantic", "geo", "time"], explanation: "duplicate: no paired candidate", label: "recommendation", withheld_signals: 0 },
          priority: { function: "priority", signals: { severity: 0.75 }, weights: { severity: 0.35 }, contributions: { severity: 0.2625 }, score: 0.55, tier: "Medium", policy_overrides: [], dropped_signals: [], explanation: "ok", label: "recommendation", withheld_signals: 0 },
          delay_risk: { function: "delay_risk", signals: {}, weights: { dept_delay_history: 0.3 }, contributions: { dept_delay_history: 0.15 }, score: cal ? 0.58 : 0.52, tier: "Medium", policy_overrides: [], dropped_signals: ["similar_cases"], explanation: "renormalised", label: "recommendation", withheld_signals: 0 },
          closure_risk: { function: "closure_risk", signals: {}, weights: {}, contributions: {}, score: null, tier: null, policy_overrides: [], dropped_signals: ["evidence_match"], explanation: "no evidence", label: "recommendation", withheld_signals: 1 },
          routing_confidence: { function: "routing_confidence", signals: {}, weights: {}, contributions: {}, score: 0.82, tier: "Critical", policy_overrides: [], dropped_signals: [], explanation: "ok", label: "recommendation", withheld_signals: 0 },
          root_cause: { function: "root_cause", signals: {}, weights: {}, contributions: {}, score: 0.65, tier: "High", policy_overrides: [], dropped_signals: [], explanation: "ok", label: "recommendation", withheld_signals: 0 },
        },
        label: "recommendation",
      }), { status: 200 });
    }
    return new Response("{}", { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);

  render(<DecisionCore />);
  expect(await screen.findByText(/FCAW Decision Core/i)).toBeInTheDocument();
  expect(screen.getByLabelText("duplicate weight bar")).toBeInTheDocument();
  await userEvent.hover(screen.getByTestId("seg-duplicate-semantic"));
  expect(screen.getByText("semantic: 45.0%")).toBeInTheDocument();
  expect(screen.getByLabelText("root_cause weight bar")).toBeInTheDocument();
  expect(screen.getByText(/rejected/i)).toBeInTheDocument();
  expect(await screen.findByText(/similar_cases: missing \(dropped\)/i)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "calibrated" }));
  await waitFor(() => {
    expect(screen.getByText("0.58")).toBeInTheDocument();
  });
});

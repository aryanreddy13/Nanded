import { render, screen } from "@testing-library/react";
import { WhyCard } from "./WhyCard";

test("WhyCard renders routing explanation, ETA range, precedents, and recommendation badge", () => {
  render(
    <WhyCard
      data={{
        grievance_id: "NS-000001",
        language: "en",
        department: "Public Works Department",
        routed_because: "Matched Roads / Potholes -> Public Works Department",
        top_precedents: [{ id: "GRV-00010", category_id: "C001", resolution_days: 3, outcome: "Resolved" }],
        eta_range: ["2026-12-10", "2026-12-15"],
        label: "recommendation",
      }}
    />,
  );
  expect(screen.getByText(/Matched Roads/i)).toBeInTheDocument();
  expect(screen.getByText(/GRV-00010/)).toBeInTheDocument();
  expect(screen.getByText(/2026-12-10 to 2026-12-15/)).toBeInTheDocument();
  expect(screen.getByText("recommendation")).toBeInTheDocument();
});

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import * as client from "../../api/client";
import { RootCauses } from "./RootCauses";

test("the brief is shown as text, without raw formatting marks, and one case reads as one", async () => {
  vi.spyOn(client.api, "rootCauses").mockResolvedValue([
    { id: "r1", asset_or_location: "water_tank@Loha", case_ids: ["NS-000001"], distinct_citizens: 1, fcaw: { score: 0.5, tier: "Medium" } },
  ] as never);
  vi.spyOn(client.api, "rootCauseBrief").mockResolvedValue({ brief: "### Permanent Fix Brief: water_tank@Loha\n- **Departments:** D006" } as never);
  const { container } = render(<RootCauses />);
  expect(await screen.findByText("Water tank, Loha")).toBeInTheDocument();
  expect(screen.getByText(/1 citizen, 1 case\./)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Permanent-fix brief" }));
  expect(await screen.findByText("Departments:")).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/\*\*|###/);
});

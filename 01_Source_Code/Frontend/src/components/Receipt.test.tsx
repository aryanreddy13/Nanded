import { render, screen } from "@testing-library/react";
import { Receipt } from "./Receipt";

test("the receipt tells the citizen to keep the number and where to use it", () => {
  render(<Receipt id="NS-000052" status="HUMAN_REVIEW" lang="en" />);
  expect(screen.getByText("NS-000052")).toBeInTheDocument();
  expect(screen.getByText(/Keep this number/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Track" })).toHaveAttribute("href", "/track");
});

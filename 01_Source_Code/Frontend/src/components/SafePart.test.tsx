import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { SafePart } from "./SafePart";

afterEach(() => vi.restoreAllMocks());

test("a part that fails says so and leaves the rest of the page standing", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  const Broken = () => { throw new Error("private detail"); };
  render(<><p>Menu</p><SafePart><Broken /></SafePart></>);
  expect(screen.getByText("Menu")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("could not be shown");
  expect(screen.queryByText(/private detail/)).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Reload the page" })).toBeInTheDocument();
});

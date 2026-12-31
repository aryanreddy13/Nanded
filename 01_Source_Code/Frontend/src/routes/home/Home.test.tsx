import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import * as client from "../../api/client";
import { Home } from "./Home";

beforeEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  vi.spyOn(client.api, "areaNear").mockResolvedValue([]);
});

test("Chat on WhatsApp opens a chat with our number", () => {
  render(<MemoryRouter><Home /></MemoryRouter>);
  const link = screen.getByRole("link", { name: /Chat on WhatsApp/ });
  expect(link).toHaveAttribute("href", "https://wa.me/918421861799?text=hi");
  expect(link).toHaveAttribute("target", "_blank");
});

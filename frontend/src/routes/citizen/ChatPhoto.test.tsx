import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { Chat } from "./Chat";

const health = (photo_check: boolean) =>
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "x", domain: "district", photo_check });
const file = new File(["x"], "road.jpg", { type: "image/jpeg" });

beforeEach(() => { sessionStorage.clear(); localStorage.clear(); });
afterEach(() => vi.restoreAllMocks());

test("a photo suggests a category that the citizen picks", async () => {
  health(true);
  const photo = vi.spyOn(client.api, "photo").mockResolvedValue({
    status: "suggested", message: "This is what your photo seems to show.", label_kind: "recommendation",
    suggestions: [{ category_id: "C001", label: "Roads / Potholes", confidence: 0.91, label_kind: "recommendation" }],
  });
  const draft = vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d1", language: "en", description: "C001", missing_details: ["taluka"], follow_up: "?", ready_to_confirm: false,
    shield: false, reply_text: "Which taluka?", category_suggestion: null, location: { taluka: null, locality: null },
    urgency: "medium", summary_en: "", sentiment: "calm", review_hint: null,
  });
  render(<Chat />);
  await userEvent.upload(await screen.findByLabelText("Add a photo"), file);
  expect(photo).toHaveBeenCalledWith(expect.objectContaining({ photo: file, language: "en", draft_id: undefined }));
  expect(await screen.findByText(/photo seems to show/)).toBeInTheDocument();
  expect(draft).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: /Roads \/ Potholes.*91%/ }));
  expect(draft).toHaveBeenCalledWith(expect.objectContaining({ text: "C001" }));
  expect(await screen.findByText("Which taluka?")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /91%/ })).not.toBeInTheDocument();
});

test("a photo that agrees with the draft offers nothing to pick", async () => {
  health(true);
  vi.spyOn(client.api, "photo").mockResolvedValue({
    status: "matches", message: "Your photo matches.", label_kind: "recommendation",
    suggestions: [{ category_id: "C001", label: "Roads / Potholes", confidence: 0.91, label_kind: "recommendation" }],
  });
  render(<Chat />);
  await userEvent.upload(await screen.findByLabelText("Add a photo"), file);
  expect(await screen.findByText("Your photo matches.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Potholes.*91%/ })).not.toBeInTheDocument();
});

test("no photo button when the server has photo checks off", async () => {
  const h = health(false);
  render(<Chat />);
  await vi.waitFor(() => expect(h).toHaveBeenCalled());
  expect(screen.queryByLabelText("Add a photo")).not.toBeInTheDocument();
});

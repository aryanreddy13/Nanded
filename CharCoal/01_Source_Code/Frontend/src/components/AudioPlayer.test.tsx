import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { AudioPlayer } from "./AudioPlayer";

test("AudioPlayer toggles play/pause and speed 1x/1.25x with accessible labels", async () => {
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});

  render(<AudioPlayer src="data:audio/mp3;base64,SUQz" lang="en" />);
  const playBtn = screen.getByRole("button", { name: /play audio/i });
  await userEvent.click(playBtn);
  expect(screen.getByRole("button", { name: /pause audio/i })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: /pause audio/i }));
  expect(screen.getByRole("button", { name: /play audio/i })).toBeInTheDocument();

  const speedBtn = screen.getByRole("button", { name: /playback speed/i });
  expect(speedBtn).toHaveTextContent("1x");
  await userEvent.click(speedBtn);
  expect(speedBtn).toHaveTextContent("1.25x");
});

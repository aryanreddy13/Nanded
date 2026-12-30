import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import * as client from "../../api/client";
import { SecurityEvents } from "./SecurityEvents";

test("SecurityEvents renders warnings and blocked unauthorised actions", async () => {
  vi.spyOn(client.api, "securityEvents").mockResolvedValue([
    {
      id: 1, event_kind: "SUSPICIOUS_CONTENT_DETECTED", category: "Privilege escalation",
      grievance_id: "NS-000042", task_id: null, source: "complaint", attempted_action: "complaint_submission",
      blocked: false, reason: "Embedded instruction requesting administrator access.",
      actor_id: null, actor_role: null, processing_continued: true, created_at: "2026-12-30T00:00:00Z",
    },
    {
      id: 2, event_kind: "TOOL_CALL_DENIED", category: "Unauthorized tool call",
      grievance_id: "NS-000042", task_id: null, source: "ai_tool", attempted_action: "grant_admin",
      blocked: true, reason: "AI tool 'grant_admin' is not in the least-privilege allowlist",
      actor_id: "AI_SYSTEM", actor_role: "ai_agent", processing_continued: true, created_at: "2026-12-30T00:00:01Z",
    },
  ]);

  render(<SecurityEvents onOpen={() => {}} version={0} />);
  expect(await screen.findByText("SUSPICIOUS_CONTENT_DETECTED")).toBeInTheDocument();
  expect(screen.getByText("WARNING")).toBeInTheDocument();
  expect(screen.getByText("BLOCKED")).toBeInTheDocument();
  expect(screen.getByText("TOOL_CALL_DENIED")).toBeInTheDocument();
});

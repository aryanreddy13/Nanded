import type { PriorityPart, PriorityScore } from "../api/types";

/** The parts of the adaptive priority in the order of the policy; used by website and app. */
export const PARTS: [PriorityPart, string][] = [
  ["sla_violation", "Missed deadlines"], ["severity", "Severity"], ["public_impact", "People affected"], ["disputes", "Disputes by the citizen"],
  ["recurrence", "Coming back"], ["hotspot", "Hotspot"], ["dependency_delay", "Waiting for other work"], ["escalations", "Earlier escalations"],
];
export const TRIGGERS: Record<string, string> = {
  dispute: "The citizen disputed the repair", original_sla: "The original deadline was missed", rework_sla: "The rework deadline was missed", supervisor_sla: "The supervisor's deadline was missed",
  senior_sla: "The senior officer's deadline was missed", rejected: "A supervisor rejected the repair",
};

/** Why "Critical" can stand next to a middling score (core/priority.py). */
export const ABOVE = "The level can be higher than the score alone gives: a category has its own lowest level, a rejected repair raises it one step, an emergency or human intervention makes it Critical, and it never falls by itself.";
/** Said when supervisors lowered the score with evidence; "" otherwise. */
export function takenOff(history: PriorityScore[]): string {
  const n = history.reduce((s, p) => s + p.points, 0);
  return n > 0 ? `Evidence recorded by a supervisor takes ${Math.round(n * 10) / 10} points off.` : "";
}

/** How long until a deadline, or since; `now` is the server's clock, which a demo can move. */
export function countdown(due: string, now: string): { text: string; late: boolean } {
  const min = Math.round((new Date(due).getTime() - new Date(now).getTime()) / 60_000), m = Math.abs(min);
  const text = m >= 2880 ? `${Math.floor(m / 1440)} days` : m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
  return { text: min < 0 ? `${text} overdue` : `${text} left`, late: min < 0 };
}

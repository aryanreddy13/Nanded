import { useEffect, useState } from "react";
import { api, type NewTasks } from "../../api/client";
import { staffText } from "../../i18n/staff";
import { useLang } from "../../i18n/useLang";
import { beep } from "../../utils/beep";

const EVERY_MS = 5_000;
const KIND: Record<string, string> = {
  assigned: "New case to accept", work_order: "Instruction from the supervisor", task_assigned: "Department task", task_transferred: "Task handed to you", assessment_asked: "Is this your work?",
  task_ready: "Task can start", task_loop: "Your decision is needed", escalation_assigned: "Handed up to you", not_accepted: "Nobody accepted this case", unidentified: "Choose the department",
  transfer_asked: "A department asks to transfer", confidential_case: "Confidential case", assessments_ready: "The departments have answered", ownership_dispute: "The departments disagree",
  citizen_answered: "The citizen answered", citizen_update: "The citizen added something", citizen_urgent: "Citizen says urgent", citizen_reminder: "The citizen sent a reminder",
};
const key = (officer: string) => `nyaya.lastTask.${officer}`;
function seen(officer: string): number { try { return Number(localStorage.getItem(key(officer))) || 0; } catch { return 0; } }
function remember(officer: string, id: number) { try { localStorage.setItem(key(officer), String(id)); } catch { /* storage blocked: told again after a reload */ } }

/** Beeps and shows a notice when the logged-in department is given work, or a citizen adds something to its case, on every screen. */
export function NewTask({ officer, onOpen, onNew }: { officer: string; onOpen: (id: string) => void; onNew: () => void }) {
  const [lang] = useLang();
  const say = (text: string) => staffText(lang, text);
  const [tasks, setTasks] = useState<NewTasks["tasks"]>([]);

  useEffect(() => {
    let last = seen(officer), live = true, asking = false;
    async function look() {
      if (asking) return;
      asking = true;
      try {
        const r = await api.newTasks(last);
        if (!live) return;
        last = r.latest;
        remember(officer, last);
        if (r.tasks.length) { setTasks((was) => [...was, ...r.tasks]); beep(); onNew(); }
      } catch { /* asked again in a moment */ } finally { asking = false; }
    }
    void look();
    const timer = setInterval(() => void look(), EVERY_MS);
    return () => { live = false; clearInterval(timer); };
  }, [officer, onNew]);

  return (
    <div role="alert" className="fixed right-4 bottom-4 z-50 w-[min(24rem,calc(100vw-2rem))]">
      {tasks.length > 0 && (
        <div className="arrive max-h-[60vh] overflow-y-auto rounded-2xl page-top on-dark p-5 shadow-[0_1rem_3rem_-1rem_rgb(6_59_44/0.6)]">
          <p className="text-[1.25rem] leading-tight font-bold">{tasks.every((t) => t.kind.startsWith("citizen_")) ? say("News from citizens") : tasks.length === 1 ? say("New work for you") : `${tasks.length} ${say("new tasks for you")}`}</p>
          <ul className="mt-2 space-y-1">
            {tasks.map((t) => (
              <li key={t.id}>{`${say(KIND[t.kind] ?? "Work order")}: `}
                <button type="button" className="font-semibold underline underline-offset-4" onClick={() => { setTasks([]); onOpen(t.grievance_id); }}>{t.grievance_id}</button>
              </li>
            ))}
          </ul>
          <button type="button" className="btn btn-quiet btn-sm mt-4" onClick={() => setTasks([])}>{say("Got it")}</button>
        </div>
      )}
    </div>
  );
}

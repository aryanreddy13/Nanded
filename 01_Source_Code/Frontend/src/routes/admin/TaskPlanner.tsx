import { useEffect, useState } from "react";
import { api, type PlannedTask, type TaskBoard, type TaskSuggestion } from "../../api/client";
import { RecBadge } from "../../components/Badge";

const PART: Record<string, string> = { category: "complaint category", asset: "asset named", authority: "works in this place", history: "handled such cases" };
interface Draft extends PlannedTask { work: string; department: string; score?: number; parts?: Record<string, number>; primary?: boolean }

/** A supervisor turns the suggestion into a plan: who takes part, what they do, and who waits for whom. */
export function TaskPlanner({ board, busy, onPlan, onCancel }: { board: TaskBoard; busy: boolean; onPlan: (tasks: PlannedTask[]) => void; onCancel?: () => void }) {
  const [hint, setHint] = useState<TaskSuggestion | null>(null);
  const [failed, setFailed] = useState(false);
  const [rows, setRows] = useState<Draft[]>([]);
  const [add, setAdd] = useState("");
  const [count, setCount] = useState(0);
  const more = board.tasks.length > 0;

  useEffect(() => {
    let live = true;
    api.taskSuggestion(board.grievance_id).then((s) => {
      if (!live) return;
      setHint(s);
      if (more) return;
      const all = s.departments.length ? s.departments : [];
      setRows(all.map((d) => ({ key: d.category_id, category_id: d.category_id, work: d.work, department: d.department_name, description: d.work, mandatory: true, after: d.after, score: d.score, parts: d.parts, primary: d.primary })));
    }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [board.grievance_id, more]);

  const change = (key: string, by: Partial<Draft>) => setRows((all) => all.map((r) => (r.key === key ? { ...r, ...by } : r)));
  const remove = (key: string) => setRows((all) => all.filter((r) => r.key !== key).map((r) => ({ ...r, after: r.after.filter((a) => a !== key) })));
  function addRow() {
    const k = hint?.kinds.find((x) => x.category_id === add);
    if (!k) return;
    setRows((all) => [...all, { key: `new-${count + 1}`, category_id: k.category_id, work: k.work, department: k.department_name, description: k.work, mandatory: true, after: [] }]);
    setCount(count + 1);
    setAdd("");
  }
  const earlier = board.tasks.map((x) => ({ key: x.id, label: `${x.number}. ${x.department_name.en}` }));
  const choices = (own: string) => [...earlier, ...rows.filter((r) => r.key !== own).map((r) => ({ key: r.key, label: `${r.department}: ${r.work}` }))];
  const ready = rows.length > 0 && rows.every((r) => r.description.trim().length >= 5);

  if (failed) return <p role="alert" className="font-medium text-red-600">The suggestion could not be loaded. Close the case and try again.</p>;
  if (!hint) return <div aria-hidden="true" className="skeleton h-24" />;
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onPlan(rows.map(({ key, category_id, description, mandatory, after }) => ({ key, category_id, description: description.trim(), mandatory, after }))); }}>
      <ol className="space-y-3">
        {rows.map((r) => (
          <li key={r.key} className="rounded-xl bg-white p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4">
              <strong className="font-semibold">{r.department}</strong>
              {!r.primary && <button type="button" className="link" onClick={() => remove(r.key)}>Leave out<span className="sr-only"> {r.department}</span></button>}
            </div>
            {r.score !== undefined && (
              <p className="text-xs text-soft">Relevance {Math.round(r.score * 100)}%<RecBadge text={hint.label} /> {Object.entries(r.parts ?? {}).filter(([, v]) => v > 0).map(([k, v]) => `${PART[k] ?? k} ${Math.round(v * 100)}`).join(", ")}</p>
            )}
            <label className="mt-2 block font-medium">What to do
              <textarea className="field mt-1" rows={2} maxLength={500} value={r.description} onChange={(e) => change(r.key, { description: e.target.value })} />
            </label>
            {choices(r.key).length > 0 && (
              <fieldset className="mt-3">
                <legend className="font-medium">Can start only after</legend>
                {choices(r.key).map((c) => (
                  <label key={c.key} className="flex items-start gap-2 py-1.5">
                    <input type="checkbox" className="mt-1 size-4 shrink-0" checked={r.after.includes(c.key)} onChange={(e) => change(r.key, { after: e.target.checked ? [...r.after, c.key] : r.after.filter((a) => a !== c.key) })} />{c.label}
                  </label>
                ))}
              </fieldset>
            )}
            <label className="mt-1 flex items-start gap-2 py-1.5"><input type="checkbox" className="mt-1 size-4 shrink-0" checked={r.mandatory} onChange={(e) => change(r.key, { mandatory: e.target.checked })} />The case cannot close without it</label>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-end gap-3">
        <label className="min-w-0 flex-1 basis-64 font-medium">Add other work
          <select className="field mt-1" value={add} onChange={(e) => setAdd(e.target.value)}>
            <option value="">Choose the kind of work</option>
            {hint.kinds.map((k) => <option key={k.category_id} value={k.category_id}>{k.work} ({k.department_name}, {k.sla_days} days)</option>)}
          </select>
        </label>
        <button type="button" className="btn btn-quiet" disabled={!add} onClick={addRow}>Add</button>
      </div>
      <div className="flex flex-wrap gap-3">
        <button type="submit" className="btn btn-primary" disabled={busy || !ready}>{more ? "Add these tasks" : "Create the tasks"}</button>
        {onCancel && <button type="button" className="btn btn-quiet" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

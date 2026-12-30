import { useEffect, useState } from "react";
import { api, type Place, type PlaceChoice, type SecondaryWork } from "../../api/client";

/** Choose the department and the kind of problem. `transfer`: a department says that its case belongs elsewhere, with a
 * reason. `place`: the supervisor's decision, also for several departments at once. The server checks the choice again. */
export function PlaceForm({ id, mode, category, suggested, action, busy, onSend, onCancel }: {
  id: string; mode: "transfer" | "place"; category: string | null; suggested?: { department_id: string; category_id?: string | null; secondary?: string[] } | null;
  action: string; busy?: boolean; onSend: (choice: PlaceChoice) => void; onCancel?: () => void;
}) {
  const [places, setPlaces] = useState<Place[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [department, setDepartment] = useState("");
  const [kind, setKind] = useState("");
  const [note, setNote] = useState("");
  const [feedback, setFeedback] = useState("");
  const [newKind, setNewKind] = useState("");
  const [noFit, setNoFit] = useState(false);
  const [more, setMore] = useState<SecondaryWork[]>([]);
  const place = mode === "place";

  const kindFor = (p: Place | undefined, wish?: string | null) =>
    p?.works.find((w) => w.category_id === wish)?.category_id ?? p?.works.find((w) => w.category_id === category)?.category_id ?? (p?.works.length === 1 ? p.works[0].category_id : "");

  const first = suggested?.department_id ?? "", wish = suggested?.category_id, others = suggested?.secondary?.join() ?? "";
  useEffect(() => {
    let live = true;
    setFailed(false);
    api.places(id).then((all) => {
      if (!live) return;
      setPlaces(all);
      const p = all.find((x) => x.department_id === first && (place || !x.has_it));
      setDepartment(p?.department_id ?? "");
      setKind(kindFor(p, wish));
      setMore(others.split(",").filter(Boolean).flatMap((d) => {
        const w = all.find((x) => x.department_id === d)?.works[0];
        return w ? [{ category_id: w.category_id, department_id: d, description: "", after_primary: false }] : [];
      }));
    }, () => { if (live) setFailed(true); });
    return () => { live = false; };
    // the suggestion fills the form once; later refreshes of the list must not undo what the person chose
  }, [id, first, wish, others]);

  const at = places?.find((p) => p.department_id === department);
  const works = at?.works ?? [];
  const change = (i: number, by: Partial<SecondaryWork>) => setMore((all) => all.map((x, j) => (j === i ? { ...x, ...by } : x)));
  const choices = (places ?? []).filter((p) => place || !p.has_it);
  const ready = !!department && (works.length === 0 || !!kind) && (place ? !noFit || newKind.trim().length > 2 : note.trim().length >= 5)
    && more.every((x) => x.category_id && x.description.trim().length >= 5);

  function send() {
    const text = note.trim();
    onSend({
      department_id: department, ...(works.length ? { category_id: kind } : {}), ...(text ? { note: text } : {}),
      ...(more.length ? { secondary: more.map((x) => ({ ...x, description: x.description.trim() })) } : {}),
      ...(feedback.trim() ? { feedback: feedback.trim() } : {}), ...(noFit ? { fits: false, new_kind: newKind.trim() } : {}),
    });
  }

  if (failed) return <p role="alert" className="font-medium text-red-600">The departments could not be loaded. Close this and try again.</p>;
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); send(); }}>
      <label className="block font-medium">Department
        <select className="field mt-1" value={department} disabled={!places} onChange={(e) => { setDepartment(e.target.value); setKind(kindFor(places?.find((p) => p.department_id === e.target.value))); }}>
          <option value="">{places ? "Choose a department" : "Loading…"}</option>
          {choices.map((p) => <option key={p.department_id} value={p.department_id}>{p.name}{p.has_it ? " (has it now)" : ""}</option>)}
        </select>
      </label>
      {works.length > 0 && (
        <label className="block font-medium">Type of problem
          <select className="field mt-1" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">Choose the type of problem</option>
            {works.map((w) => <option key={w.category_id} value={w.category_id}>{w.name}{w.confidential ? " (confidential)" : ""}</option>)}
          </select>
        </label>
      )}
      {at?.any_work && <p className="text-soft">This department has no types of its own. The complaint keeps the one it has.</p>}
      <label className="block font-medium">{place ? "Reason (needed when you decide differently from the AI)" : "Why does it belong there?"}
        <textarea className="field mt-1" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {place && places && (
        <details open={more.length > 0 || undefined} className="rounded-xl bg-white p-4">
          <summary className="cursor-pointer font-semibold">More departments, or a new type of problem</summary>
          <div className="mt-3 space-y-4">
            {more.map((x, i) => (
              <fieldset key={i} className="space-y-3 border-l-4 border-road pl-4">
                <legend className="sr-only">Supporting department {i + 1}</legend>
                <label className="block font-medium">Work of a supporting department
                  <select className="field mt-1" value={x.category_id && `${x.department_id}|${x.category_id}`} onChange={(e) => { const [d, c] = e.target.value.split("|"); change(i, { department_id: d, category_id: c ?? "" }); }}>
                    <option value="">Choose the department and its work</option>
                    {places.filter((p) => p.department_id !== department && p.works.length > 0).map((p) => (
                      <optgroup key={p.department_id} label={p.name}>{p.works.map((w) => <option key={w.category_id} value={`${p.department_id}|${w.category_id}`}>{p.name}: {w.name}</option>)}</optgroup>
                    ))}
                  </select>
                </label>
                <label className="block font-medium">What it has to do
                  <input className="field mt-1" maxLength={500} value={x.description} onChange={(e) => change(i, { description: e.target.value })} />
                </label>
                <label className="flex items-start gap-2"><input type="checkbox" className="mt-1 size-4 shrink-0" checked={x.after_primary} onChange={(e) => change(i, { after_primary: e.target.checked })} />Only after the main department is done</label>
                <button type="button" className="link" onClick={() => setMore((all) => all.filter((_, j) => j !== i))}>Remove</button>
              </fieldset>
            ))}
            {more.length < 8 && <button type="button" className="btn btn-quiet btn-sm" onClick={() => setMore((all) => [...all, { category_id: "", description: "", after_primary: false }])}>Add a supporting department</button>}
            <label className="flex items-start gap-2"><input type="checkbox" className="mt-1 size-4 shrink-0" checked={noFit} onChange={(e) => setNoFit(e.target.checked)} />No type in the list really fits</label>
            {noFit && <label className="block font-medium">What would you call it?<input className="field mt-1" maxLength={80} value={newKind} onChange={(e) => setNewKind(e.target.value)} /></label>}
            <label className="block font-medium">Note about the recommendation (optional)
              <textarea className="field mt-1" rows={2} maxLength={500} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
            </label>
          </div>
        </details>
      )}
      <div className="flex flex-wrap gap-3">
        <button type="submit" className="btn btn-primary" disabled={busy || !ready}>{action}</button>
        {onCancel && <button type="button" className="btn btn-quiet" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

import { useEffect, useState } from "react";
import { api, type Assignees, type CategoryRow } from "../../api/client";

/** Choose who takes a case, and its category when it has none. The server checks the choice again. */
export function AssignForm({ id, category, current, action, disabled, onAssign }: {
  id: string; category: string | null; current?: string | null; action: string; disabled?: boolean;
  onAssign: (officer: string, category?: string) => void;
}) {
  const [cats, setCats] = useState<CategoryRow[]>([]);
  const [picked, setPicked] = useState("");
  const [who, setWho] = useState<Assignees | null>(null);
  const [officer, setOfficer] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => { if (!category) api.categories().then(setCats).catch(() => setFailed(true)); }, [category]);
  useEffect(() => {
    if (!category && !picked) return;
    let live = true;
    setFailed(false);
    api.assignees(id, picked || undefined).then((a) => {
      if (!live) return;
      const officers = a.officers.filter((o) => o.officer_id !== current);
      setWho({ ...a, officers });
      setOfficer(officers[0]?.officer_id ?? "");
    }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [id, category, picked, current]);

  return (
    <div className="space-y-3">
      {!category && (
        <label className="block font-medium">Category
          <select className="field mt-1" value={picked} onChange={(e) => setPicked(e.target.value)}>
            <option value="">Choose a category</option>
            {cats.map((c) => <option key={c.category_id} value={c.category_id}>{c.category} / {c.subcategory}</option>)}
          </select>
        </label>
      )}
      {who && who.officers.length > 0 && (
        <label className="block font-medium">Officer
          <select className="field mt-1" value={officer} onChange={(e) => setOfficer(e.target.value)}>
            {who.officers.map((o) => <option key={o.officer_id} value={o.officer_id}>{o.name}, {o.officer_id} ({o.open} of {o.max_load} open)</option>)}
          </select>
        </label>
      )}
      {who && !who.covered && who.officers.length > 0 && <p className="text-soft">No officer covers this taluka, so you can choose anyone qualified in the department.</p>}
      {who && who.officers.length === 0 && <p className="text-soft">No other officer can take this case.</p>}
      {failed && <p role="alert" className="font-medium text-red-600">The officers could not be loaded. Close this and try again.</p>}
      <button type="button" className="btn btn-primary" disabled={disabled || !officer} onClick={() => onAssign(officer, picked || undefined)}>{action}</button>
    </div>
  );
}

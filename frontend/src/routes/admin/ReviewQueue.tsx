import { useEffect, useState } from "react";
import { ApiError, api, type ReviewItem } from "../../api/client";

interface Fcaw { score: number; contributions?: Record<string, number> }

function DupPair({ item }: { item: ReviewItem }) {
  const p = item.payload as { candidate_id?: string; fcaw?: Fcaw };
  const [texts, setTexts] = useState<Record<string, string>>({});
  useEffect(() => {
    const ids = [item.grievance_id, p.candidate_id].filter(Boolean) as string[];
    Promise.all(ids.map((id) => api.grievance(id).then((g) => [id, g.description] as const).catch(() => [id, "(unavailable)"] as const)))
      .then((pairs) => setTexts(Object.fromEntries(pairs)));
  }, [item.grievance_id, p.candidate_id]);
  return (
    <div className="mt-1">
      <div className="grid grid-cols-2 gap-2">
        {[item.grievance_id, p.candidate_id ?? ""].map((id) => (
          <div key={id} className="rounded bg-slate-50 p-1">
            <div className="text-xs font-semibold">{id}</div>
            <div>{texts[id] ?? "…"}</div>
          </div>
        ))}
      </div>
      {p.fcaw && (
        <div className="mt-1 text-xs">
          FCAW duplicate score <strong>{p.fcaw.score.toFixed(2)}</strong>
          <span className="ml-1 rounded bg-indigo-100 px-1">recommendation</span>
          {p.fcaw.contributions && (
            <span className="ml-2">
              {Object.entries(p.fcaw.contributions).map(([k, v]) => `${k} ${v.toFixed(2)}`).join(" · ")}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

export function ReviewQueue() {
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const load = () => api.reviewQueue().then(setItems).catch(() => setItems([]));
  useEffect(() => { load(); }, []);
  async function decide(id: number, decision: "approve" | "reject" | "request_info") {
    try { await api.decide(id, { decision }); setMsg(`${decision} recorded for item ${id}`); load(); }
    catch (e) { setMsg(e instanceof ApiError ? e.message : "network error"); }
  }
  return (
    <section>
      <h2 className="mb-2 font-semibold">Human review queue</h2>
      {msg && <p className="mb-2 text-sm">{msg}</p>}
      <ul className="space-y-2">
        {items.map((i) => (
          <li key={i.id} className="rounded border bg-white p-2 text-sm">
            <span className="mr-2 rounded bg-slate-100 px-1 text-xs uppercase">{i.kind}</span>
            <strong>{i.grievance_id}</strong>: {i.reason}
            {i.kind === "dup" && <DupPair item={i} />}
            <div className="mt-1 flex gap-2">
              <button className="rounded bg-emerald-600 px-2 text-white" onClick={() => decide(i.id, "approve")}>
                {i.kind === "dup" ? "Link to incident" : "Approve"}
              </button>
              <button className="rounded bg-slate-500 px-2 text-white" onClick={() => decide(i.id, "reject")}>Reject suggestion</button>
              <button className="rounded border px-2" onClick={() => decide(i.id, "request_info")}>Request info</button>
            </div>
          </li>
        ))}
        {items.length === 0 && <li className="text-sm text-slate-500">Nothing waiting.</li>}
      </ul>
    </section>
  );
}

import { useEffect, useState } from "react";
import { ApiError, api, userId, type ReviewItem } from "../../api/client";
import { FcawBars, type FcawResult } from "../../components/FcawBars";

function plainReason(item: ReviewItem): string {
  const r = item.reason.toLowerCase();
  if (item.kind === "sensitive") return "Held in Shield Mode: sensitive case requires human review";
  if (item.kind === "dup") return "Possible duplicate: human confirmation needed before linking";
  if (item.kind === "reassign") return "Workload check: supervisor approval needed to reassign";
  if (item.kind === "supervisor") return "Needs supervisor: no eligible officer or outside jurisdiction";
  if (item.kind === "closure") return "Closure verification: senior officer review required";
  if (r.includes("disagree")) return "Needs review: AI checks disagree on category or routing";
  return item.reason || "Needs human review";
}

function DupPair({ item, onOpen }: { item: ReviewItem; onOpen?: (id: string) => void }) {
  const p = item.payload as { candidate_id?: string; fcaw?: FcawResult };
  const [texts, setTexts] = useState<Record<string, string>>({});
  useEffect(() => {
    const ids = [item.grievance_id, p.candidate_id].filter(Boolean) as string[];
    Promise.all(ids.map((id) => api.grievance(id).then((g) => [id, g.description] as const).catch(() => [id, "(unavailable)"] as const)))
      .then((pairs) => setTexts(Object.fromEntries(pairs)));
  }, [item.grievance_id, p.candidate_id]);
  const fcawRes: FcawResult | null = p.fcaw
    ? {
        ...p.fcaw,
        function: p.fcaw.function ?? "duplicate",
        tier: p.fcaw.tier ?? (p.fcaw.score >= 0.8 ? "Critical" : p.fcaw.score >= 0.6 ? "High" : "Medium"),
        label: p.fcaw.label ?? "recommendation",
        contributions: p.fcaw.contributions ?? {},
      }
    : null;
  return (
    <div className="mt-2">
      <div className="grid grid-cols-2 gap-2">
        {[item.grievance_id, p.candidate_id ?? ""].map((id) => (
          <div key={id} className="rounded bg-stone-50 p-2">
            <button type="button" onClick={() => id && onOpen?.(id)} className="font-mono text-xs font-semibold text-indigo-800 underline">
              {id}
            </button>
            <div className="text-xs">{texts[id] ?? "…"}</div>
          </div>
        ))}
      </div>
      {fcawRes && <FcawBars title="FCAW duplicate score" result={fcawRes} />}
    </div>
  );
}

function ReassignPicker({
  item,
  disabled,
  disabledReason,
  onDecide,
}: {
  item: ReviewItem;
  disabled: boolean;
  disabledReason?: string;
  onDecide: (officer: string) => void;
}) {
  const options = ((item.payload as { eligible_officers?: string[] }).eligible_officers) ?? [];
  const [officer, setOfficer] = useState(options[0] ?? "");
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <label className="text-xs">Reassign to
        <select aria-label="Reassign to" className="ml-1 rounded border p-0.5" value={officer} onChange={(e) => setOfficer(e.target.value)}>
          {options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      </label>
      <button
        type="button"
        title={disabled ? disabledReason : undefined}
        className="rounded bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-300"
        disabled={disabled || !officer}
        onClick={() => onDecide(officer)}
      >
        Reassign
      </button>
      <span className="text-xs text-slate-500">your approval is recorded as the supervisor sign-off</span>
    </div>
  );
}

function ClosureChecksStrip({ item }: { item: ReviewItem }) {
  const p = item.payload as {
    checks?: {
      geo_ok?: boolean | null;
      geo_km?: number | null;
      speed_ratio?: number | null;
      red_flags?: string[];
      flags?: string[];
      reused?: unknown[];
      location_source?: string | null;
    };
    fcaw?: FcawResult;
  };
  const c = p.checks;
  const red = new Set(c?.red_flags ?? []);
  const soft = new Set(c?.flags ?? []);
  const reusedCount = Array.isArray(c?.reused) ? c.reused.length : 0;
  const isFast = soft.has("fast_closure") || (c?.speed_ratio != null && c.speed_ratio < 0.25);
  return (
    <div className="mt-2 space-y-2">
      {c && (
        <div className="flex flex-wrap gap-1.5 text-[11px]">
          {(red.has("geo_mismatch") || c.geo_ok === false) && (
            <span className="rounded bg-red-100 px-2 py-0.5 font-semibold text-red-900">
              geo_mismatch{c.geo_km != null ? `: ${c.geo_km} km away` : ""}
            </span>
          )}
          {isFast && (
            <span className="rounded bg-amber-100 px-2 py-0.5 font-semibold text-amber-950">
              fast closure (ratio {c.speed_ratio?.toFixed(3) ?? "low"})
            </span>
          )}
          <span className={`rounded px-2 py-0.5 font-semibold ${reusedCount > 0 || red.has("reused_evidence") ? "bg-red-100 text-red-900" : "bg-stone-100 text-slate-700"}`}>
            reused-evidence check: {reusedCount > 0 || red.has("reused_evidence") ? `${reusedCount} match(es)` : "clear (0 matches)"}
          </span>
          {c.location_source && (
            <span className="rounded bg-sky-100 px-2 py-0.5 font-medium text-sky-900">
              GPS source: {c.location_source.toUpperCase()}
            </span>
          )}
          <span className="rounded bg-indigo-100 px-2 py-0.5 font-semibold text-indigo-950">
            Stays open ({item.grievance?.status ?? "IN_PROGRESS"})
          </span>
        </div>
      )}
      {p.fcaw && <FcawBars title="Closure risk" result={p.fcaw} />}
    </div>
  );
}

export function ReviewQueue({
  onOpen,
  currentUser,
  currentLevel,
  demoMode = false,
}: {
  onOpen?: (id: string) => void;
  currentUser?: string;
  currentLevel?: number;
  demoMode?: boolean;
}) {
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [errToast, setErrToast] = useState<string | null>(null);
  const activeUser = currentUser !== undefined ? currentUser : userId.get();
  const activeLevel = currentLevel !== undefined ? currentLevel : (userId.getLevel() || (activeUser ? 2 : 0));

  const load = () => api.reviewQueue().then(setItems).catch(() => setItems([]));
  useEffect(() => { load(); }, []);

  async function decide(id: number, decision: "approve" | "reject" | "request_info", officer?: string) {
    setErrToast(null);
    setMsg(null);
    const body = officer ? { decision, officer_id: officer, approved_by: activeUser } : { decision };
    try {
      await api.decide(id, body);
      setMsg(`${decision} recorded for item ${id}`);
      load();
    } catch (e) {
      setErrToast(e instanceof ApiError ? e.message : "network error");
    }
  }

  async function aiSuggestClose(gid: string) {
    setErrToast(null);
    setMsg(null);
    try {
      const r = await api.aiSuggest(gid, "close");
      setMsg(`${r.rule_id}: ${r.note}`);
    } catch (e) {
      setErrToast(e instanceof ApiError ? e.message : "action refused");
    }
  }

  return (
    <section className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <h2 className="mb-2 font-bold text-indigo-950">Human review queue</h2>
      {!activeUser && (
        <div role="status" className="mb-3 rounded-lg border border-amber-300 bg-amber-50 p-2 text-xs font-medium text-amber-950">
          Choose an officer to act
        </div>
      )}
      {errToast && (
        <div role="alert" className="mb-3 rounded-lg border border-red-400 bg-red-50 p-2 text-xs font-semibold text-red-900">
          Action refused: {errToast}
        </div>
      )}
      {msg && <p className="mb-2 text-xs font-semibold text-emerald-700">{msg}</p>}
      <ul className="space-y-2">
        {items.map((i) => {
          const needsSup = i.kind === "supervisor" || i.kind === "reassign";
          const supBlocked = needsSup && activeLevel < 2;
          const disabled = !activeUser || supBlocked;
          const tip = !activeUser ? "Choose an officer to act" : (supBlocked ? "Requires a supervisor (L2)" : undefined);

          return (
            <li key={i.id} className="rounded-lg border border-stone-200 bg-white p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-stone-100 px-1.5 py-0.5 text-xs font-semibold uppercase">{i.kind}</span>
                {needsSup && (
                  <span className="rounded bg-amber-100 px-1.5 py-0.5 text-xs font-semibold text-amber-900">
                    requires supervisor
                  </span>
                )}
                <button type="button" onClick={() => onOpen?.(i.grievance_id)} className="font-mono font-bold text-indigo-800 underline">
                  {i.grievance_id}
                </button>
                <span>{plainReason(i)}</span>
              </div>
              <details className="mt-1 text-xs text-slate-500">
                <summary className="cursor-pointer underline">details</summary>
                <div>Raw reason: {i.reason}</div>
              </details>
              {i.kind === "dup" && <DupPair item={i} onOpen={onOpen} />}
              {i.kind === "reassign" && (
                <ReassignPicker item={i} disabled={disabled} disabledReason={tip} onDecide={(o) => decide(i.id, "approve", o)} />
              )}
              {i.kind === "closure" && <ClosureChecksStrip item={i} />}
              <div className="mt-2 flex gap-2">
                {i.kind !== "reassign" && (
                  <button
                    type="button"
                    disabled={disabled}
                    title={tip}
                    className="rounded bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-300"
                    onClick={() => decide(i.id, "approve")}
                  >
                    {i.kind === "dup" ? "Link to incident" : "Approve"}
                  </button>
                )}
                <button
                  type="button"
                  disabled={disabled}
                  title={tip}
                  className="rounded bg-slate-600 px-2.5 py-1 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-300"
                  onClick={() => decide(i.id, "reject")}
                >
                  Reject suggestion
                </button>
                <button
                  type="button"
                  disabled={disabled}
                  title={tip}
                  className="rounded border px-2.5 py-1 text-xs disabled:cursor-not-allowed disabled:opacity-50"
                  onClick={() => decide(i.id, "request_info")}
                >
                  Request info
                </button>
                {demoMode && i.kind === "sensitive" && (
                  <button
                    type="button"
                    disabled={!activeUser}
                    title={!activeUser ? "Choose an officer to act" : "Demo policy gate test"}
                    className="rounded border border-amber-400 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-indigo-950 hover:bg-amber-100 disabled:opacity-50"
                    onClick={() => void aiSuggestClose(i.grievance_id)}
                  >
                    AI suggests close <span className="ml-1 rounded bg-amber-200 px-1 text-[9px] uppercase">demo</span>
                  </button>
                )}
              </div>
            </li>
          );
        })}
        {items.length === 0 && <li className="text-sm text-slate-500">Nothing waiting.</li>}
      </ul>
    </section>
  );
}

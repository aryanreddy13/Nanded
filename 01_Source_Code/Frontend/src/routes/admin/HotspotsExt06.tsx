import { useState, useSyncExternalStore } from "react";
import { ApiError, api, session, type Ext06Hotspot, type Ext06HotspotDetail, type Ext06Inspection } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { useLoad } from "../../utils/useLoad";
import { CaseLink, ListState, PageHead, sentence } from "./ui";

/** The server names a hotspot by its category, taluka and place. */
const place = (id: string) => { const [cat, taluka, ...rest] = id.replace(/^HS-/, "").replace(/_/g, " ").split("-"); return `${rest.join("-")}, ${taluka} (${cat})`; };
type Decision = "approve" | "reject" | "request_more_info";

function Detail({ d, onOpen }: { d: Ext06HotspotDetail; onOpen: (id: string) => void }) {
  const near = d.blast_radius.affected_cases;
  return (
    <div className="mt-4 space-y-3 rounded-xl bg-ground p-4">
      {d.graph.hypotheses.length === 0 && <p>There are too few separate incidents to suggest a cause.</p>}
      {d.graph.hypotheses.map((h) => (
        <div key={h.id} className="space-y-1">
          <p className="font-medium">{h.hypothesis}<RecBadge /></p>
          <p><strong className="font-semibold">It could also be:</strong> {h.alternative_explanations.join("; ")}</p>
          {h.missing_information.length > 0 && <p><strong className="font-semibold">Not known:</strong> {h.missing_information.join("; ")}</p>}
        </div>
      ))}
      <p><strong className="font-semibold">Within {d.blast_radius.radius_km} km:</strong> {near.length === 0 && "no other case"}
        {near.map((c) => <span key={c.grievance_id} className="mr-3"><CaseLink id={c.grievance_id} onOpen={onOpen} /> <span className="text-soft">{c.distance_km} km</span></span>)}
        {!!d.blast_radius.other_departments && <span className="text-soft">and {d.blast_radius.other_departments} of other departments</span>}</p>
      {d.blast_radius.affected_assets.length > 0 && <p><strong className="font-semibold">Equipment near:</strong> {d.blast_radius.affected_assets.map((a) => `${a.name} (${a.distance_km} km${a.connected ? ", connected" : ""})`).join(", ")}</p>}
      <p className="text-xs text-soft">Nearness is an estimate. It does not show that one problem caused the other.</p>
    </div>
  );
}

function Inspection({ i, supervisor, onDecide }: { i: Ext06Inspection; supervisor: boolean; onDecide: (id: number, decision: Decision, note: string) => Promise<void> }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const short = note.trim().length < 5;
  const act = async (d: Decision) => { setBusy(true); try { await onDecide(i.id, d, note.trim()); } finally { setBusy(false); } };
  return (
    <li className="sheet p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-5"><strong className="font-semibold">{place(i.hotspot_id)}</strong><span className="font-medium">{sentence(i.status)}{i.task_id && `, task ${i.task_id}`}</span></div>
      <p className="mt-1">{i.root_cause}</p>
      <p className="mt-1 text-soft">What to look at: {i.suggested_scope}</p>
      {i.decision_note && <p className="mt-1 text-soft">Decision{i.decided_by && ` by ${i.decided_by}`}: {i.decision_note}</p>}
      {supervisor && ["pending", "info_requested"].includes(i.status) && (
        <div className="mt-3 space-y-3">
          <label className="block font-medium">Your reason<input className="field mt-1" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void act("approve")}>Approve &amp; create task</button>
            {i.status === "pending" && <button type="button" className="btn btn-quiet btn-sm" disabled={busy || short} onClick={() => void act("request_more_info")}>Ask for more information</button>}
            <button type="button" className="btn btn-quiet btn-sm" disabled={busy || short} onClick={() => void act("reject")}>Reject</button>
          </div>
        </div>
      )}
    </li>
  );
}

/** Places where the problem keeps coming back, and the inspections proposed for them. */
export function HotspotsExt06({ onOpen, version }: { onOpen: (id: string) => void; version: number }) {
  const spots = useLoad<Ext06Hotspot[]>(() => api.ext06Hotspots(), version);
  const checks = useLoad<Ext06Inspection[]>(() => api.ext06Inspections(), version);
  const [detail, setDetail] = useState<Ext06HotspotDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const supervisor = (useSyncExternalStore(session.subscribe, session.get)?.level ?? 0) >= 2;
  const say = (e: unknown) => setError(e instanceof ApiError ? sentence(e.message) : "The server could not be reached. Try again.");

  async function toggle(id: string) {
    setError(null);
    if (detail?.hotspot_id === id) { setDetail(null); return; }
    try { setDetail(await api.ext06Hotspot(id)); } catch (e) { say(e); }
  }
  async function decide(id: number, decision: Decision, note: string) {
    setError(null);
    try { await api.decideExt06Inspection(id, { decision, note }); await checks.reload(); } catch (e) { say(e); }
  }
  const h = spots.data ?? [];
  return (
    <section>
      <PageHead title={<>Recurring problems<RecBadge /></>} note="Several reports of one incident count once. A place is recurring when separate incidents keep happening there." />
      {error && <p role="alert" className="mb-4 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
      <ListState data={spots.data} failed={spots.failed} reload={() => void spots.reload()} empty="No place has repeated problems yet.">
        <ul className="sheet px-5">
          {h.map((x) => (
            <li key={x.hotspot_id} className="border-b border-line py-4 last:border-0">
              <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
                <div className="min-w-0">
                  <strong className="text-base font-semibold">{x.locality}, {x.taluka} ({x.category_id})</strong>{x.classification === "recurring" && <span className="ml-2 font-semibold text-red-600">Recurring</span>}
                  <p>{x.report_count} reports, {x.distinct_incident_count} separate {x.distinct_incident_count === 1 ? "incident" : "incidents"}{x.post_repair_recurrences > 0 && `, ${x.post_repair_recurrences} after a repair`}</p>
                  <p className="text-soft">{x.avg_interval_days != null && `About ${Math.round(x.avg_interval_days)} days apart. `}{x.grievance_ids.slice(0, 6).map((g) => <span key={g} className="mr-3"><CaseLink id={g} onOpen={onOpen} /></span>)}</p>
                </div>
                <button type="button" className="btn btn-quiet btn-sm" aria-expanded={detail?.hotspot_id === x.hotspot_id} onClick={() => void toggle(x.hotspot_id)}>Possible cause and surroundings</button>
              </div>
              {detail?.hotspot_id === x.hotspot_id && <Detail d={detail} onOpen={onOpen} />}
            </li>
          ))}
        </ul>
      </ListState>
      <div className="mt-10"><PageHead title="Proposed inspections" note="An inspection looks for the cause before the problem comes back. A supervisor decides." /></div>
      <ListState data={checks.data} failed={checks.failed} reload={() => void checks.reload()} empty="No inspection is proposed.">
        <ul className="space-y-3">{(checks.data ?? []).map((i) => <Inspection key={i.id} i={i} supervisor={supervisor} onDecide={decide} />)}</ul>
      </ListState>
    </section>
  );
}

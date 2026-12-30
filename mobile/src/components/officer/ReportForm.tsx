import { useState } from "react";
import type { ClosureResult, GrievanceDetail } from "../../../../frontend/src/api/types";
import { officer } from "../../lib/officer";
import { staff, type StagedPhoto } from "../../lib/staff";
import { whereAmI } from "../../lib/where";
import { Button, Field, Notice } from "../ui";
import { Bold, PhotoPick, Section, Soft, failure, useLoad } from "./kit";

const ACTIVE = ["ASSIGNED", "IN_PROGRESS", "REOPENED"];

function closureMessage(r: ClosureResult): string {
  const noted = r.red_flags.length ? ` The checks noted: ${r.red_flags.map((f) => f.replace(/_/g, " ")).join(", ")} (recommendation).` : "";
  if (r.outcome === "provisionally_closed") return `Sent to the citizen for approval. When they approve, the case closes and the supervisor gets the final report by email.${noted}`;
  const flags = r.red_flags.map((f) => f.replace(/_/g, " ")).join(", ");
  const seen = r.photo_check?.still_shows;
  return `Sent to a senior officer to verify (${r.rule_id})${flags ? `: ${flags}` : ""}.${seen ? ` The photo still looks like "${seen}" (${Math.round((r.photo_check?.confidence ?? 0) * 100)}%, recommendation).` : ""}`;
}

function useRun(onChanged: () => void) {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function run(act: () => Promise<string>) {
    setBusy(true); setDone(null); setError(null);
    try { setDone(await act()); onChanged(); } catch (e) { setError(failure(e)); } finally { setBusy(false); }
  }
  return { busy, done, error, setError, run };
}

/** The officer's final report of a case. It goes to the citizen for approval. */
export function ReportForm({ g, version, onChanged }: { g: GrievanceDetail; version: number; onChanged: () => void }) {
  const active = ACTIVE.includes(g.status), mine = officer.get()?.officer_id === g.officer_id;
  const reports = useLoad(() => (active && mine ? staff.closureReports(g.grievance_id) : Promise.resolve(null)), version);
  const [action, setAction] = useState("");
  const [photos, setPhotos] = useState<StagedPhoto[]>([]);
  const [place, setPlace] = useState<{ lat: number; lon: number } | null>(null);
  const { busy, done, error, setError, run } = useRun(onChanged);
  if (!active && !done) return null;
  return (
    <>
      {done && <Notice kind="info" text={done} />}
      {error && <Notice text={error} />}
      {active && !mine && <Soft>{g.officer_id ? `Only ${g.officer_id}, the assigned officer, can submit the final report.` : "Assign an officer before the work can be reported."}</Soft>}
      {active && mine && (reports.data?.waiting ? <Notice kind="info" text="Your report is waiting for a senior officer, because the citizen cannot be asked. You can send another only after they decide." /> : (
        <Section title="Final report">
          <Field label="What was done" multiline maxLength={2000} value={action} onChangeText={setAction} />
          {action.trim().length < 5 && <Soft>Write at least 5 characters about the work. Then you can submit the report.</Soft>}
          {g.evidence_mode === "before_after" && <Bold>This category needs a photo from before the work and one from after. The citizen's photo counts as the one from before.</Bold>}
          {g.evidence_mode === "officer_note" && <Bold>This category needs a clear work note. Photos are optional.</Bold>}
          <PhotoPick photos={photos} onChange={setPhotos} staged />
          <Button kind="quiet" icon="location-outline" label={place ? "Location added" : "Add my location"} onPress={() => void whereAmI(true).then((p) => { if (p) setPlace({ lat: p.lat, lon: p.lon }); else setError("Location not available. You can submit without it."); })} />
          <Button label="Submit the final report" disabled={busy || action.trim().length < 5} onPress={() => void run(async () => {
            const said = closureMessage(await staff.closureReport(g.grievance_id, { officer_id: g.officer_id!, action_text: action.trim(), photos, lat: place?.lat, lon: place?.lon }));
            setAction(""); setPhotos([]); setPlace(null);
            return said;
          })} />
        </Section>
      ))}
    </>
  );
}

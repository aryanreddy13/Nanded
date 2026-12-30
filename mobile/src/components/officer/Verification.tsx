import { useState } from "react";
import { View } from "react-native";
import type { VerificationAct, VerificationCycleItem, VerificationQueueData, VerificationQueueItem, VerificationView } from "../../../../frontend/src/api/types";
import { staff, type StagedPhoto } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Button, Card, Field, LinkButton, Notice, T } from "../ui";
import { Bold, CaseLink, Fold, Head, ListState, PhotoPick, Priority, Rec, Section, Select, SignedPhoto, Soft, failure, sentence, useLoad, when } from "./kit";

const ACT: Record<VerificationAct, string> = {
  outcome: "Record the inspection", inspect: "Send somebody to look", approve: "Accept and close", reject: "Not fixed, reopen", more_evidence: "Ask for better evidence",
};
const ORDER: VerificationAct[] = ["outcome", "inspect", "approve", "more_evidence", "reject"];
const STAGE: Record<string, string> = { before: "Before the work", after: "After the work", inspection: "From the inspection" };

/** The buttons the server allows for one case, and the form behind each. The server checks every one again. */
function Actions({ id, can, inspectors = [], task, onDone }: { id: string; can: VerificationAct[]; inspectors?: VerificationView["inspectors"]; task?: string; onDone: (said: string) => void }) {
  const [open, setOpen] = useState<VerificationAct | null>(null);
  const [note, setNote] = useState("");
  const [to, setTo] = useState("");
  const [outcome, setOutcome] = useState("");
  const [photos, setPhotos] = useState<StagedPhoto[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const show = (a: VerificationAct | null) => { setOpen(a); setNote(""); setPhotos([]); setError(null); };

  async function send() {
    if (!open) return;
    setBusy(true); setError(null);
    const text = note.trim();
    try {
      if (open === "inspect") await staff.assignFieldVerification(id, { officer_id: to, note: text });
      else if (open === "outcome") await staff.recordFieldOutcome(id, task!, { outcome, note: text, photos: photos.map((p) => p.uri) });
      else await staff.decideVerification(id, { decision: open === "more_evidence" ? "request_more_evidence" : open, note: text });
      onDone({ inspect: `${to} was asked to look.`, outcome: "The inspection was saved. A supervisor decides now.", approve: "Accepted. The case is closed.", reject: "The same case is open again, with a new deadline for the rework.", more_evidence: "The officer was asked for better evidence." }[open]);
      show(null);
    } catch (e) { setError(failure(e)); } finally { setBusy(false); }
  }
  const acts = ORDER.filter((a) => can.includes(a) && (a !== "outcome" || task) && (a !== "inspect" || inspectors.length > 0));
  if (!acts.length) return null;
  if (!open) return <View style={{ gap: 8 }}>{acts.map((a, i) => <Button key={a} kind={i === 0 ? "primary" : "quiet"} label={ACT[a]} onPress={() => show(a)} />)}</View>;
  return (
    <View style={{ gap: 12, borderTopWidth: 1, borderColor: color.line, paddingTop: 12 }}>
      {open === "inspect" && <Select label="Officer" none="Choose somebody who did not do the repair" value={to} onPick={setTo} options={inspectors.map((o) => ({ value: o.officer_id, label: `${o.name}, ${o.officer_id} (${o.department_id})` }))} />}
      {open === "outcome" && <Select label="What you found" none="Choose" value={outcome} onPick={setOutcome} options={[{ value: "RESOLVED", label: "The problem is solved" }, { value: "NOT_RESOLVED", label: "The problem is still there" }, { value: "INCONCLUSIVE", label: "It cannot be said" }]} />}
      <Field label={open === "inspect" ? "What to look at (optional)" : open === "outcome" ? "Describe it" : "Your reason"} multiline maxLength={1000} value={note} onChangeText={setNote} />
      {open === "outcome" && <PhotoPick photos={photos} onChange={setPhotos} />}
      {error && <Notice text={error} />}
      <Button kind={open === "reject" ? "danger" : "primary"} label={ACT[open]} disabled={busy || (open === "inspect" ? !to : note.trim().length < 5 || (open === "outcome" && !outcome))} onPress={() => void send()} />
      <LinkButton label="Cancel" onPress={() => show(null)} />
    </View>
  );
}

function Cycle({ c, label }: { c: VerificationCycleItem; label: string }) {
  return (
    <View style={{ gap: 8 }}>
      <Bold>Repair {c.number}: {sentence(c.state)}</Bold>
      <Soft>{[`reported ${when(c.report?.created_at ?? c.opened_at)}`, c.report?.officer_id, c.reminders_sent > 0 && `${c.reminders_sent} reminder${c.reminders_sent > 1 ? "s" : ""} to the citizen`].filter(Boolean).join(", ")}</Soft>
      {c.report && <T>{c.report.action_text}</T>}
      {c.evidence.filter((e) => e.url).map((e) => (
        <SignedPhoto key={e.id} url={e.url!} name={STAGE[e.stage] ?? sentence(e.stage)} note={[e.photo_taken_at && `taken ${when(e.photo_taken_at)}`, e.photo_lat != null && "with a position", e.software && `edited with ${e.software}`].filter(Boolean).join(", ")} />
      ))}
      {c.result && (
        <View>
          <Bold>Evidence check: {sentence(c.result)}<Rec text={label} /></Bold>
          {(c.report_check?.findings ?? []).map((f, i) => <T key={i}>{sentence(f.code)}</T>)}
          <Soft>A missing place or time in a photo is not a sign of cheating.</Soft>
        </View>
      )}
      {c.citizen_answer && <Bold>The citizen {c.citizen_answer.answer === "ACCEPTED" ? "accepted the repair" : "said it is not fixed"}{c.citizen_answer.reason && `: ${c.citizen_answer.reason}`}</Bold>}
      {c.field_verifications.map((f) => <T key={f.task_id}><Bold>Inspection {f.task_id.split("-T").pop()}:</Bold> {f.outcome ? sentence(f.outcome) : "under way"}{f.note && `. ${f.note}`}{f.recorded_by && ` (${f.recorded_by})`}</T>)}
      {c.events.length > 0 && <Fold title={`Steps (${c.events.length})`}>{c.events.map((e, i) => <T key={i} size={15}><T size={15} tone={color.soft}>{when(e.at)} </T>{sentence(e.note)}</T>)}</Fold>}
    </View>
  );
}

/** Every reported repair of a case, what the evidence check found, and what this officer may do. */
export function VerificationPanel({ id, version, onChanged }: { id: string; version: number; onChanged: () => void }) {
  const { data, failed, reload } = useLoad(() => staff.verification(id), version);
  const [done, setDone] = useState<string | null>(null);
  if (!data) return failed ? <Soft>The verification could not be loaded.</Soft> : null;
  if (!data.cycles.length) return null;
  const task = data.cycles[0].field_verifications.find((f) => !f.outcome)?.task_id;
  return (
    <Section title="Verification of the repair">
      <Cycle c={data.cycles[0]} label={data.label} />
      {done && <Notice kind="info" text={done} />}
      <Actions id={id} can={data.can ?? []} inspectors={data.inspectors} task={task} onDone={(said) => { setDone(said); void reload(); onChanged(); }} />
      {data.cycles.length > 1 && <Fold title={`Earlier repairs (${data.cycles.length - 1})`}>{data.cycles.slice(1).map((c) => <Cycle key={c.id} c={c} label={data.label} />)}</Fold>}
    </Section>
  );
}

const GROUPS: [keyof Omit<VerificationQueueData, "officer_stats" | "label">, string][] = [
  ["unresponsive", "The citizen did not answer"], ["flagged", "The evidence raised a question"], ["insufficient", "Not enough evidence"],
  ["verification_required", "A person has to verify"], ["pending_field", "Inspection under way"], ["more_evidence", "Waiting for better evidence"],
  ["awaiting_citizen", "Waiting for the citizen"], ["disputed", "Not accepted, being repaired again"],
];
/** Every reported repair that is not settled, once each, by what it waits for. */
export function VerificationQueue({ onOpen, version, onChanged }: { onOpen: (id: string) => void; version: number; onChanged: () => void }) {
  const { data, failed, reload } = useLoad(staff.verificationQueue, version);
  const [done, setDone] = useState<string | null>(null);
  const groups = GROUPS.map(([key, title]) => ({ key, title, items: (data?.[key] ?? []) as VerificationQueueItem[] })).filter((g) => g.items.length);
  return (
    <>
      <Head title="Verification of repairs" note="Silence never closes a case: when the citizen does not answer, a person decides. The evidence check only points things out." />
      {done && <Notice kind="info" text={done} />}
      <ListState data={data && groups} failed={failed} reload={() => void reload()} empty="No reported repair is waiting.">
        {groups.map((g) => (
          <View key={g.key} style={{ gap: 10 }}>
            <T weight="bold" size={20}>{`${g.title} (${g.items.length})`}</T>
            {g.items.map((i) => (
              <Card key={i.cycle_id}>
                <View>
                  <CaseLink id={i.grievance_id} onOpen={onOpen} /><Priority level={i.priority} /><Bold>{sentence(i.state)}</Bold>
                  <Soft>{[`Repair ${i.number}`, i.officer_id, `reported ${when(i.opened_at)}`, i.reminders_sent > 0 && `${i.reminders_sent} reminders`, i.sensitive && "protected"].filter(Boolean).join(", ")}</Soft>
                  {i.result && <T>Evidence check: {sentence(i.result)}<Rec text={data!.label} /></T>}
                </View>
                <Actions id={i.grievance_id} can={i.can.filter((a) => a !== "inspect" && a !== "outcome")} onDone={(said) => { setDone(`${i.grievance_id}: ${said}`); void reload(); onChanged(); }} />
                {i.can.includes("inspect") && <LinkButton label="See the photos or send somebody to look" onPress={() => onOpen(i.grievance_id)} />}
              </Card>
            ))}
          </View>
        ))}
      </ListState>
      {!!data?.officer_stats.length && (
        <Section title="Reported repairs by officer">
          <Soft>A count for people to look at, not a judgement.</Soft>
          {data.officer_stats.map((o) => <View key={o.officer_id}><Bold>{o.officer_id}</Bold><T>{o.submitted} reported, {o.confirmed} accepted, {o.rejected} not accepted, {o.flagged} flagged</T></View>)}
        </Section>
      )}
    </>
  );
}

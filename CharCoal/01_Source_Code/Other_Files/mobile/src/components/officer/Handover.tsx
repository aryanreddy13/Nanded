import { useState } from "react";
import type { GrievanceDetail, Guess, Place } from "../../../../frontend/src/api/types";
import { staff } from "../../lib/staff";
import { PlacePicker } from "../Choices";
import { Button, Field, Notice, T } from "../ui";
import { Bold, Section, Soft, failure, useLoad, when } from "./kit";

/** Accept or Transfer for the department, and the choice of a department for the supervisor. Several departments at once: on the website. */
export function Handover({ g, onChanged }: { g: GrievanceDetail; onChanged: () => void }) {
  const h = g.handover, can = h?.can ?? [], asked = h?.moves?.find((m) => m.state === "asked");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!h || (!can.length && !h.waiting && !asked && !done)) return null;
  const transfer = can.includes("transfer");

  async function run(act: () => Promise<string>) {
    setBusy(true); setDone(null); setError(null);
    try { setDone(await act()); setOpen(false); onChanged(); } catch (e) { setError(failure(e)); } finally { setBusy(false); }
  }
  const accept = () => run(async () => { await staff.accept(g.grievance_id); return "Accepted. The citizen was told, and the work can begin."; });
  const send = (department_id: string, category_id: string | undefined, text: string) => run(async () => {
    if (!transfer) { await staff.assign(g.grievance_id, { department_id, ...(category_id ? { category_id } : {}), ...(text ? { note: text } : {}) }); return "Sent. The department and the citizen were told."; }
    const r = await staff.transfer(g.grievance_id, { department_id, ...(category_id ? { category_id } : {}), reason: text });
    return r.state === "done" ? "Transferred. The other department and the citizen were told." : `The supervisor decides now: ${r.why ?? "your request was sent"}.`;
  });

  return (
    <Section title={can.includes("accept") ? "Is this case yours?" : "Department"}>
      {asked && <Notice kind="info" text={`${asked.from_name ?? "The department"} wants to transfer this case to ${asked.to_name}: ${asked.reason}. The supervisor decides.`} />}
      {h.waiting && !asked && !!h.accept_by && <Soft>{can.includes("accept") ? "Please answer" : "The department should answer"} by {when(h.accept_by)}. After that the supervisor is told.</Soft>}
      {h.waiting && h.ai_unsure && <Bold>The AI was not sure about this department. Please check it.</Bold>}
      {h.waiting && h.final && <Soft>The supervisor chose this department for good, so it cannot be transferred.</Soft>}
      {(h.waiting || can.includes("place")) && !!h.ranking?.length && <Ranking items={h.ranking} />}
      {done && <Notice kind="info" text={done} />}
      {error && <Notice text={error} />}
      {!open && can.includes("accept") && <Button label="Accept" disabled={busy} onPress={() => void accept()} />}
      {!open && transfer && <Button kind="quiet" label="Transfer to another department" disabled={busy} onPress={() => { setDone(null); setOpen(true); }} />}
      {!open && can.includes("place") && <Button kind={g.officer_id ? "quiet" : "primary"} label={g.officer_id ? "Send to another department" : "Choose the department"} disabled={busy} onPress={() => { setDone(null); setOpen(true); }} />}
      {open && <Choose g={g} transfer={transfer} first={asked ? { department_id: asked.to, category_id: asked.to_category_id } : transfer ? undefined : h.ranking?.[0]} busy={busy} onSend={(d, c, text) => void send(d, c, text)} onCancel={() => setOpen(false)} />}
    </Section>
  );
}

function Ranking({ items }: { items: Guess[] }) {
  return (
    <>
      <Bold>Departments the AI thinks of (recommendation)</Bold>
      {items.map((x) => <T key={x.department_id}>{Math.round(x.score)} of 100, {x.department_name}{x.work ? `, ${x.work}` : ""}. {x.reasons.join(", ")}.</T>)}
    </>
  );
}

function Choose({ g, transfer, first, busy, onSend, onCancel }: {
  g: GrievanceDetail; transfer: boolean; first?: { department_id: string; category_id?: string | null }; busy: boolean;
  onSend: (department: string, kind: string | undefined, text: string) => void; onCancel: () => void;
}) {
  const { data, failed, reload } = useLoad(() => staff.places(g.grievance_id));
  const [picked, setPicked] = useState<string | null>(null);
  const [kind, setKind] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [list, setList] = useState<"department" | "kind" | null>(null);
  if (!data) return failed ? <><Notice text="The departments could not be loaded." /><Button kind="quiet" label="Try again" onPress={() => void reload()} /></> : <Soft>Loading…</Soft>;
  const choices = data.filter((p) => !transfer || !p.has_it), at: Place | undefined = choices.find((p) => p.department_id === (picked ?? first?.department_id)), works = at?.works ?? [];
  const wish = [kind, picked ? null : first?.category_id, g.category_id, works.length === 1 ? works[0].category_id : null], work = wish.map((k) => works.find((w) => w.category_id === k)).find(Boolean);
  const ready = !!at && (!works.length || !!work) && (!transfer || text.trim().length >= 5);
  return (
    <>
      <Bold>Department</Bold>
      <Button kind="quiet" label={at?.name ?? "Choose a department"} onPress={() => setList("department")} />
      {works.length > 0 && <><Bold>Type of problem</Bold><Button kind="quiet" label={work?.name ?? "Choose the type of problem"} onPress={() => setList("kind")} /></>}
      {at?.any_work && <Soft>This department has no types of its own. The complaint keeps the one it has.</Soft>}
      <PlacePicker open={list !== null} search={list === "kind" ? "Search a type of problem" : "Search a department"} onClose={() => setList(null)}
        places={list === "kind" ? works.map((w) => ({ id: w.category_id, label: w.name })) : list ? choices.map((p) => ({ id: p.department_id, label: p.name })) : []}
        onPick={(p) => { if (list === "kind") setKind(p.id); else { setPicked(p.id); setKind(null); } setList(null); }} />
      <Field label={transfer ? "Why does it belong there?" : "Reason (needed when you decide differently from the AI)"} multiline maxLength={500} value={text} onChangeText={setText} />
      <Button label={transfer ? "Transfer" : "Send"} disabled={busy || !ready} onPress={() => { if (at) onSend(at.department_id, work?.category_id, text.trim()); }} />
      <Button kind="quiet" label="Cancel" onPress={onCancel} />
    </>
  );
}

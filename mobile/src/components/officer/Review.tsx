import { useEffect, useState } from "react";
import { View } from "react-native";
import type { FcawResult, ReviewItem } from "../../../../frontend/src/api/types";
import { staff } from "../../lib/staff";
import { Button, Card, Notice, T } from "../ui";
import { AssignForm, ClosureReports, Fcaw } from "./CaseView";
import { Bold, CaseLink, Head, ListState, Rec, Select, Soft, failure, sentence, useLoad } from "./kit";

function plainReason(i: ReviewItem): string {
  const known: Record<string, string> = {
    sensitive: "Held in Shield Mode: sensitive case requires human review", dup: "Possible duplicate: human confirmation needed before linking", reassign: "Workload check: supervisor approval needed to reassign",
    supervisor: "Needs supervisor: no eligible officer or outside jurisdiction", closure: "Closure verification: senior officer review required",
  };
  return known[i.kind] ?? (i.reason.toLowerCase().includes("disagree") ? "Needs review: AI checks disagree on category or routing" : i.reason || "Needs human review");
}
const KIND: Record<string, string> = { dup: "Duplicate", low_confidence: "Low confidence", closure: "Closure", supervisor: "Supervisor", reassign: "Reassignment", sensitive: "Sensitive" };
const DECIDED = { approve: "Approved", reject: "Suggestion rejected", request_info: "More information requested" };
type Decision = keyof typeof DECIDED;
/** Approving gives the case to somebody, so without a suggested or current officer one has to be chosen. */
const needsOfficer = (i: ReviewItem) => ["supervisor", "low_confidence", "sensitive"].includes(i.kind) && !i.grievance?.officer_id && !(i.payload as { route?: { officer_id?: string } } | null)?.route?.officer_id;

function DupPair({ item, onOpen }: { item: ReviewItem; onOpen: (id: string) => void }) {
  const p = item.payload as { candidate_id?: string; fcaw?: { score: number } };
  const [texts, setTexts] = useState<Record<string, string>>({});
  const ids = [item.grievance_id, p.candidate_id].filter(Boolean) as string[];
  useEffect(() => {
    let live = true;
    for (const id of ids) staff.grievance(id).then((g) => g.description, () => "(unavailable)").then((v) => { if (live) setTexts((was) => ({ ...was, [id]: v })); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids.join()]);
  return (
    <View style={{ gap: 10 }}>
      {ids.map((id) => <View key={id}><CaseLink id={id} onOpen={onOpen} /><T>{texts[id] ?? "Loading…"}</T></View>)}
      {p.fcaw && <T>Likeness {p.fcaw.score.toFixed(2)}<Rec /></T>}
    </View>
  );
}

function Reassign({ item, disabled, onDecide }: { item: ReviewItem; disabled: boolean; onDecide: (o: string) => void }) {
  const options = (item.payload as { eligible_officers?: string[] }).eligible_officers ?? [];
  const [to, setTo] = useState(options[0] ?? "");
  return (
    <View style={{ gap: 10 }}>
      <Select label="Reassign to" none="Choose an officer" value={to} onPick={setTo} options={options.map((o) => ({ value: o, label: o }))} />
      <Button label="Reassign" disabled={disabled || !to} onPress={() => onDecide(to)} />
      <Soft>Your approval is recorded as the supervisor sign-off.</Soft>
    </View>
  );
}

export function Review({ onOpen, version, level, onChanged }: { onOpen: (id: string) => void; version: number; level: number; onChanged: () => void }) {
  const { data, failed, reload } = useLoad(staff.reviewQueue, version);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function decide(i: ReviewItem, decision: Decision, to?: string, category?: string) {
    setBusy(true); setMsg(null); setError(null);
    try {
      await staff.decide(i.id, { decision, ...(to ? { officer_id: to } : {}), ...(category ? { category_id: category } : {}) });
      setMsg(`${DECIDED[decision]}: ${i.grievance_id}${to ? `, assigned to ${to}` : ""}`);
      void reload(); onChanged();
    } catch (e) { setError(`Action refused: ${failure(e)}`); } finally { setBusy(false); }
  }
  return (
    <>
      <Head title="Human review" note="AI is unsure about these, or a rule sends them to a person. Your decision goes on the audit ledger." />
      {error && <Notice text={error} />}
      {msg && <Notice kind="info" text={msg} />}
      <ListState data={data} failed={failed} reload={() => void reload()} empty="Nothing is waiting for review.">
        {(data ?? []).map((i) => {
          const sup = ["supervisor", "reassign", "closure"].includes(i.kind), off = busy || (sup && level < 2), noOwner = needsOfficer(i);
          return (
            <Card key={i.id}>
              <View style={{ gap: 4 }}>
                <CaseLink id={i.grievance_id} onOpen={onOpen} /><Soft>{KIND[i.kind] ?? sentence(i.kind)}{sup && ", requires supervisor"}</Soft>
                <Bold>{plainReason(i)}</Bold>
                {!!i.reason && i.reason !== plainReason(i) && <Soft>Recorded reason: {i.reason}</Soft>}
              </View>
              {i.state === "info_requested" && <Notice kind="info" text={`Waiting for more information${i.asked_by ? `, asked by ${i.asked_by}` : ""}. It stays here until someone decides.`} />}
              {i.kind === "dup" && <DupPair item={i} onOpen={onOpen} />}
              {i.kind === "reassign" && <Reassign item={i} disabled={off} onDecide={(o) => void decide(i, "approve", o)} />}
              {i.kind === "closure" && <><ClosureReports id={i.grievance_id} latest /><Fcaw title="Closure risk" result={(i.payload as { fcaw?: FcawResult }).fcaw} /></>}
              {noOwner && <AssignForm id={i.grievance_id} category={i.grievance?.category_id ?? null} disabled={off} action="Approve and assign" onAssign={(o, c) => void decide(i, "approve", o, c)} />}
              {i.kind !== "reassign" && !noOwner && <Button label={i.kind === "dup" ? "Link to incident" : "Approve"} disabled={off} onPress={() => void decide(i, "approve")} />}
              <Button kind="quiet" label={i.kind === "closure" ? "Not fixed" : "Reject suggestion"} disabled={off} onPress={() => void decide(i, "reject")} />
              {i.state !== "info_requested" && <Button kind="quiet" label="Request info" disabled={off} onPress={() => void decide(i, "request_info")} />}
            </Card>
          );
        })}
      </ListState>
    </>
  );
}

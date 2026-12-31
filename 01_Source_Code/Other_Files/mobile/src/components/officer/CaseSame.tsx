import { useState } from "react";
import { View } from "react-native";
import type { CitizenUpdate, GrievanceDetail, UrgentReason } from "../../../../frontend/src/api/types";
import { staff } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Button, Card, Field, Notice, T } from "../ui";
import { Bold, Section, Soft, failure, statusName, when } from "./kit";

const WHY: Record<UrgentReason, string> = { danger: "someone is hurt or in danger", worse: "it got worse", near_site: "near a school or hospital", other: "another reason" };
const KIND = { same: "Same problem", help: "Needs help personally", still: "Still a problem at this citizen's place" };

function Update({ u, id, onDone }: { u: CitizenUpdate; id: string; onDone: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const title = u.emergency ? "Emergency words from the citizen" : u.urgent ? `Citizen says urgent${u.reason ? `: ${WHY[u.reason]}` : ""}` : "Citizen update";
  async function send() {
    setBusy(true); setError(null);
    try { await staff.answerUpdate(id, u.id, text.trim()); onDone(); } catch (e) { setError(failure(e)); } finally { setBusy(false); }
  }
  return (
    <Card>
      <View>
        <T weight="bold">{title}</T>
        <Soft>{when(u.at)}{u.from_follower ? ", from somebody who follows the case" : ""}</Soft>
      </View>
      {!!u.text && <T>{u.text}</T>}
      {u.urgent && !u.answered_at && !!u.reply_by && <T weight="semibold" tone={u.late ? color.red : color.roadDeep}>{u.late ? "Answer is late, the supervisor is told. It was due " : "Answer by "}{when(u.reply_by)}</T>}
      {u.answered_at ? <Soft>Answered {when(u.answered_at)}: {u.answer}</Soft> : (
        <>
          <Field label="Answer to the citizen" value={text} onChangeText={setText} maxLength={1000} multiline />
          <Button label="Send answer" disabled={busy || text.trim().length < 5} onPress={() => void send()} />
        </>
      )}
      {error && <Notice text={error} />}
    </Card>
  );
}

/** What citizens added and the cases beside this one. Nobody is named. Area incidents are managed on the website. */
export function CaseSame({ g, onChanged }: { g: GrievanceDetail; onChanged: () => void }) {
  const ups = [...(g.citizen_updates ?? [])].sort((a, b) => Number(b.urgent && !b.answered_at) - Number(a.urgent && !a.answered_at));
  return (
    <>
      {!!g.area_incident && <Notice kind="info" icon="people" text={`Area incident: ${g.area_incident.title}`} />}
      {!!g.main_case && <Bold>{g.link_kind ? KIND[g.link_kind] : "Belongs to"}. Main case {g.main_case.grievance_id}: {statusName(g.main_case.status)}</Bold>}
      {ups.map((u) => <Update key={u.id} u={u} id={g.grievance_id} onDone={onChanged} />)}
      {!!g.linked_cases?.length && <Section title="Linked cases">{g.linked_cases.map((x) => <T key={x.grievance_id} tone={x.kind === "help" ? color.red : color.ink}>{x.grievance_id}: {KIND[x.kind]}, {statusName(x.status)}</T>)}</Section>}
    </>
  );
}

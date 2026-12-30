import { useState } from "react";
import { View } from "react-native";
import { officer } from "../../lib/officer";
import { staff } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Button, Card, Notice, T } from "../ui";
import type { QueueRow } from "../../../../frontend/src/api/types";
import { People } from "../SameProblem";
import { CaseSame } from "./CaseSame";
import { Handover } from "./Handover";
import { ReportForm } from "./ReportForm";
import { Bold, CaseLink, Chip, Fact, Head, ListState, Row, Soft, StaffPhoto, statusName, useLoad, when } from "./kit";

/** The cases of a department: accept or transfer them and submit the final report. The supervisor sees every case and can choose
 *  its department. Everything else, such as tasks, questions and reviews, is on the website. */
export function MyWork({ onOpen, version }: { onOpen: (id: string) => void; version: number }) {
  const me = officer.get(), sup = (me?.level ?? 0) >= 2;
  const [byPeople, setByPeople] = useState(false);
  const { data: all, failed, reload } = useLoad(() => staff.queue(byPeople ? "people" : undefined), version + Number(byPeople) * 1_000_000);
  const data = all;
  const first = (r: QueueRow) => Number(r.status === "CLOSED") * 2 - Number(sup ? !r.officer_id && r.status !== "CLOSED" : !!r.handover?.waiting && r.officer_id === me?.officer_id); // what waits for a decision is on top
  const urgent = (r: QueueRow) => Number(r.status === "CLOSED") * 4 - Number(!!r.emergency || r.link_kind === "help") * 2 - Number(!!r.urgent); // personal help is never hidden behind the main case
  const rows = data && [...data].sort((a, b) => urgent(a) - urgent(b) || (byPeople ? (b.people ?? 0) - (a.people ?? 0) : first(a) - first(b)) || a.due_at.localeCompare(b.due_at));
  return (
    <>
      <Head title={sup ? "All cases" : "Our cases"} note={data ? `${data.filter((r) => r.status !== "CLOSED").length} open` : undefined} />
      {sup && <Soft>Asking departments, reviews, escalations and the map are on the website.</Soft>}
      <Row><Chip label="By deadline" on={!byPeople} onPress={() => setByPeople(false)} /><Chip label="Most people first" on={byPeople} onPress={() => setByPeople(true)} /></Row>
      <ListState data={rows} failed={failed} reload={() => void reload()} empty="There is no case at the moment. New ones appear here by themselves.">
        {(rows ?? []).map((r) => {
          const due = r.rework?.due_at ?? r.due_at, late = r.status !== "CLOSED" && r.status !== "PROVISIONALLY_CLOSED" && new Date(due).getTime() < Date.now();
          return (
            <Card key={r.grievance_id}>
              <View style={{ gap: 4 }}>
                <People n={r.people} lang="en" />
                <CaseLink id={r.grievance_id} onOpen={onOpen} />
                <T>{r.summary_en ?? (r.sensitive ? "Confidential" : "No summary")}</T>
                {r.emergency && <Notice kind="emergency" icon="warning-outline" text="Emergency" />}
                {r.urgent && <Notice icon="alert-circle-outline" text="Citizen says urgent, answer needed" />}
                {r.link_kind === "help" && <Bold>Needs help personally, near {r.main_case_id}</Bold>}
                <Soft>{[r.category_name, r.taluka].filter(Boolean).join(", ")}</Soft>
                <Bold>{r.handover?.waiting ? (r.officer_id === me?.officer_id ? "Accept or transfer" : "Waiting for the department to accept") : statusName(r.status)}</Bold>
                {r.status !== "CLOSED" && <T size={15} tone={late ? color.red : color.soft}>{late ? "Overdue since" : "Due"} {when(due)}</T>}
              </View>
            </Card>
          );
        })}
      </ListState>
    </>
  );
}

export function OfficerCase({ id, version, onChanged }: { id: string; version: number; onChanged: () => void }) {
  const { data: g, failed, reload } = useLoad(() => staff.grievance(id), version);
  const photos = useLoad(() => staff.casePhotos(id), version);
  if (!g) return failed ? <><Notice text={`${id} could not be loaded.`} /><Button kind="quiet" icon="refresh" label="Try again" onPress={() => void reload()} /></> : <Soft>Loading…</Soft>;
  return (
    <>
      <People n={g.people} lang="en" />
      <T size={20}>{g.description}</T>
      <CaseSame g={g} onChanged={onChanged} />
      {photos.data?.map((p, i) => <StaffPhoto key={p.id} path={`/api/grievances/${encodeURIComponent(id)}/photos/${encodeURIComponent(p.id)}`} name={`Photo ${i + 1} from the citizen`} note="" />)}
      <Card>
        <Row>
          <Fact name="Status">{statusName(g.status)}</Fact>
          <Fact name="Due">{when(g.deadlines?.rework.at(-1)?.due_at ?? g.due_at)}</Fact>
          <Fact name="Taluka">{g.taluka ?? "Not set"}</Fact>
          <Fact name="Responsible">{g.department_name?.en ?? (g.officer_id ? g.department_id : "Nobody yet")}</Fact>
        </Row>
      </Card>
      {g.status === "PROVISIONALLY_CLOSED" && <Notice kind="info" text="The report is with the citizen, who approves or refuses the work." />}
      {g.status === "CLOSED" && <Notice kind="info" text="The case is closed. The supervisor gets the final report by email." />}
      <Handover g={g} onChanged={onChanged} />
      <ReportForm g={g} version={version} onChanged={onChanged} />
    </>
  );
}

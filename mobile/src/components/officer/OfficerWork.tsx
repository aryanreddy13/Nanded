import { View } from "react-native";
import { officer } from "../../lib/officer";
import { staff } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Button, Card, Notice, T } from "../ui";
import { ReportForm } from "./ReportForm";
import { Bold, CaseLink, Fact, Head, ListState, Row, Soft, StaffPhoto, statusName, useLoad, when } from "./kit";

/** What the app shows every officer, a supervisor too: the cases given to them and, in each one, the final report to submit. Everything
 *  else, such as acknowledging a case, giving its work to somebody or supervising, is on the website. */
export function MyWork({ onOpen, version }: { onOpen: (id: string) => void; version: number }) {
  const me = officer.get(), sup = (me?.level ?? 0) >= 2;
  const { data: all, failed, reload } = useLoad(staff.queue, version);
  const data = all && (sup ? all.filter((r) => r.officer_id === me!.officer_id) : all); // the server gives a supervisor every case
  const rows = data && [...data].sort((a, b) => Number(a.status === "CLOSED") - Number(b.status === "CLOSED") || a.due_at.localeCompare(b.due_at));
  return (
    <>
      <Head title="My cases" note={data ? `${data.filter((r) => r.status !== "CLOSED").length} open` : undefined} />
      {sup && <Soft>Supervisor work, such as assigning, reviewing and escalations, is on the website.</Soft>}
      <ListState data={rows} failed={failed} reload={() => void reload()} empty="No case is given to you at the moment. New ones appear here by themselves.">
        {(rows ?? []).map((r) => {
          const due = r.rework?.due_at ?? r.due_at, late = r.status !== "CLOSED" && r.status !== "PROVISIONALLY_CLOSED" && new Date(due).getTime() < Date.now();
          return (
            <Card key={r.grievance_id}>
              <View style={{ gap: 4 }}>
                <CaseLink id={r.grievance_id} onOpen={onOpen} />
                <T>{r.summary_en ?? (r.sensitive ? "Confidential" : "No summary")}</T>
                {r.emergency && <Notice kind="emergency" icon="warning-outline" text="Emergency" />}
                <Soft>{[r.category_name, r.taluka].filter(Boolean).join(", ")}</Soft>
                <Bold>{statusName(r.status)}</Bold>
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
  const photos = useLoad(() => staff.casePhotos(id));
  if (!g) return failed ? <><Notice text={`${id} could not be loaded.`} /><Button kind="quiet" icon="refresh" label="Try again" onPress={() => void reload()} /></> : <Soft>Loading…</Soft>;
  return (
    <>
      <T size={20}>{g.description}</T>
      {photos.data?.map((p, i) => <StaffPhoto key={p.id} path={`/api/grievances/${encodeURIComponent(id)}/photos/${encodeURIComponent(p.id)}`} name={`Photo ${i + 1} from the citizen`} note="" />)}
      <Card>
        <Row>
          <Fact name="Status">{statusName(g.status)}</Fact>
          <Fact name="Due">{when(g.deadlines?.rework.at(-1)?.due_at ?? g.due_at)}</Fact>
          <Fact name="Taluka">{g.taluka ?? "Not set"}</Fact>
          <Fact name="Responsible">{g.officer_id ?? "Nobody yet"}</Fact>
        </Row>
      </Card>
      {g.status === "PROVISIONALLY_CLOSED" && <Notice kind="info" text="The report is with the citizen, who approves or refuses the work." />}
      {g.status === "CLOSED" && <Notice kind="info" text="The case is closed. The supervisor gets the final report by email." />}
      <ReportForm g={g} version={version} onChanged={onChanged} />
    </>
  );
}

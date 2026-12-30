import { useState } from "react";
import { View } from "react-native";
import type { Ext06HotspotDetail, Ext06Inspection } from "../../../../frontend/src/api/types";
import { staff } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Button, Card, Field, Notice, T } from "../ui";
import { Bold, CaseLink, Head, ListState, Rec, Row, Soft, failure, sentence, useLoad } from "./kit";

const place = (id: string) => { const [cat, taluka, ...rest] = id.replace(/^HS-/, "").replace(/_/g, " ").split("-"); return `${rest.join("-")}, ${taluka} (${cat})`; };
type Decision = "approve" | "reject" | "request_more_info";

function Detail({ d, onOpen }: { d: Ext06HotspotDetail; onOpen: (id: string) => void }) {
  const b = d.blast_radius;
  return (
    <View style={{ gap: 8, borderTopWidth: 1, borderColor: color.line, paddingTop: 12 }}>
      {d.graph.hypotheses.length === 0 && <T>There are too few separate incidents to suggest a cause.</T>}
      {d.graph.hypotheses.map((h) => <View key={h.id} style={{ gap: 6 }}><T>{h.hypothesis}<Rec /></T><T>It could also be: {h.alternative_explanations.join("; ")}</T>{h.missing_information.length > 0 && <T>Not known: {h.missing_information.join("; ")}</T>}</View>)}
      <Bold>Within {b.radius_km} km</Bold>
      {b.affected_cases.length === 0 && <T>No other case.</T>}
      {b.affected_cases.map((c) => <Row key={c.grievance_id}><CaseLink id={c.grievance_id} onOpen={onOpen} /><Soft>{c.distance_km} km</Soft></Row>)}
      {!!b.other_departments && <Soft>And {b.other_departments} of other departments</Soft>}
      {b.affected_assets.length > 0 && <T>Equipment near: {b.affected_assets.map((a) => `${a.name} (${a.distance_km} km${a.connected ? ", connected" : ""})`).join(", ")}</T>}
      <Soft>Nearness is an estimate. It does not show that one problem caused the other.</Soft>
    </View>
  );
}

function Inspection({ i, sup, onDecide }: { i: Ext06Inspection; sup: boolean; onDecide: (id: number, d: Decision, note: string) => Promise<void> }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const short = note.trim().length < 5;
  const act = async (d: Decision) => { setBusy(true); try { await onDecide(i.id, d, note.trim()); } finally { setBusy(false); } };
  return (
    <Card>
      <View style={{ gap: 4 }}>
        <Bold>{place(i.hotspot_id)}</Bold><T weight="semibold" tone={color.road}>{sentence(i.status)}{i.task_id && `, task ${i.task_id}`}</T>
        <T>{i.root_cause}</T><Soft>What to look at: {i.suggested_scope}</Soft>
        {!!i.decision_note && <Soft>Decision{i.decided_by && ` by ${i.decided_by}`}: {i.decision_note}</Soft>}
      </View>
      {sup && ["pending", "info_requested"].includes(i.status) && (
        <>
          <Field label="Your reason" maxLength={1000} value={note} onChangeText={setNote} />
          <Button label="Approve & create task" disabled={busy} onPress={() => void act("approve")} />
          {i.status === "pending" && <Button kind="quiet" label="Ask for more information" disabled={busy || short} onPress={() => void act("request_more_info")} />}
          <Button kind="danger" label="Reject" disabled={busy || short} onPress={() => void act("reject")} />
        </>
      )}
    </Card>
  );
}

/** Places where the problem keeps coming back, and the inspections proposed for them. */
export function Hotspots({ onOpen, version, sup }: { onOpen: (id: string) => void; version: number; sup: boolean }) {
  const spots = useLoad(staff.hotspots, version), checks = useLoad(staff.inspections, version);
  const [detail, setDetail] = useState<Ext06HotspotDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function toggle(id: string) {
    setError(null);
    if (detail?.hotspot_id === id) { setDetail(null); return; }
    try { setDetail(await staff.hotspot(id)); } catch (e) { setError(failure(e)); }
  }
  async function decide(id: number, decision: Decision, note: string) {
    setError(null);
    try { await staff.decideInspection(id, { decision, note }); await checks.reload(); } catch (e) { setError(failure(e)); }
  }
  return (
    <>
      <Head title="Recurring problems" rec note="Several reports of one incident count once. A place is recurring when separate incidents keep happening there." />
      {error && <Notice text={error} />}
      <ListState data={spots.data} failed={spots.failed} reload={() => void spots.reload()} empty="No place has repeated problems yet.">
        {(spots.data ?? []).map((x) => (
          <Card key={x.hotspot_id}>
            <View style={{ gap: 4 }}>
              <Bold>{x.locality}, {x.taluka} ({x.category_id})</Bold>{x.classification === "recurring" && <T weight="semibold" tone={color.red}>Recurring</T>}
              <T>{x.report_count} reports, {x.distinct_incident_count} separate {x.distinct_incident_count === 1 ? "incident" : "incidents"}{x.post_repair_recurrences > 0 && `, ${x.post_repair_recurrences} after a repair`}</T>
              {x.avg_interval_days != null && <Soft>About {Math.round(x.avg_interval_days)} days apart</Soft>}
              <Row>{x.grievance_ids.slice(0, 6).map((g) => <CaseLink key={g} id={g} onOpen={onOpen} />)}</Row>
            </View>
            <Button kind="quiet" label="Possible cause and surroundings" onPress={() => void toggle(x.hotspot_id)} />
            {detail?.hotspot_id === x.hotspot_id && <Detail d={detail} onOpen={onOpen} />}
          </Card>
        ))}
      </ListState>
      <Head title="Proposed inspections" note="An inspection looks for the cause before the problem comes back. A supervisor decides." />
      <ListState data={checks.data} failed={checks.failed} reload={() => void checks.reload()} empty="No inspection is proposed.">
        {(checks.data ?? []).map((i) => <Inspection key={i.id} i={i} sup={sup} onDecide={decide} />)}
      </ListState>
    </>
  );
}

import { File } from "expo-file-system";
import { useState, type ReactNode } from "react";
import { Platform, View } from "react-native";
import type { PolicyApplied, PolicyChecked, PolicyProblem } from "../../../../frontend/src/api/types";
import { ApiError } from "../../lib/api";
import { staff, type PolicySource } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Button, Card, Field, LinkButton, Notice, T } from "../ui";
import { Bold, CaseLink, Chip, Fold, Head, ListState, Row, Section, Soft, dayText, failure, useLoad, when } from "./kit";

const words = (id: string) => id.replace(/_/g, " ");
/** What it was and what it becomes; only the value when nothing changes. */
const change = (from: string | number | null, to: string | number | null) => (from === to || from == null ? String(to ?? "None") : `${from} becomes ${to ?? "None"}`);
type Changed = { grievance_id: string; department: (string | null)[]; due_at: string[]; asks: string[] };
const Cases = ({ rows, onOpen }: { rows: Changed[]; onOpen: (id: string) => void }) => (
  <>{rows.map((c, i) => <View key={i}><CaseLink id={c.grievance_id} onOpen={onOpen} /><T>Department {change(c.department[0], c.department[1])}. Due {change(dayText(c.due_at[0]), dayText(c.due_at[1]))}.</T><Soft>Asked of the citizen: {c.asks.map(words).join(", ") || "nothing new"}</Soft></View>)}</>
);

function Preview({ p, onOpen }: { p: Extract<PolicyChecked, { result: "valid" }>; onOpen: (id: string) => void }) {
  const d = p.differences;
  return (
    <View style={{ gap: 12 }}>
      <Notice kind="info" icon="checkmark" text={`V${p.version} is valid. ${p.open_cases_total} open ${p.open_cases_total === 1 ? "case" : "cases"} would change.`} />
      {p.warnings.map((w) => <Notice key={w} kind="info" text={w} />)}
      <Soft>{d.categories.length} categories change, {d.departments_added.length} new departments, {d.fields_added.length} new questions, {d.local_rules.added} local rules added, {d.local_rules.changed} changed, {d.local_rules.removed} removed</Soft>
      {d.categories.length > 0 && <Fold title={`Categories (${d.categories.length})`}>{d.categories.map((c) => (
        <View key={c.category_id}><Bold>{c.category_id} {c.name}{c.new && " (new)"}</Bold><T size={15}>Department {change(c.department[0], c.department[1])}. Days {change(c.sla_days[0], c.sla_days[1])}. Days for rework {change(c.rework_sla_days[0], c.rework_sla_days[1])}.</T>
          {(c.fields_added.length > 0 || c.fields_removed.length > 0) && <Soft>{[c.fields_added.length && `Added: ${c.fields_added.map(words).join(", ")}`, c.fields_removed.length && `Removed: ${c.fields_removed.map(words).join(", ")}`].filter(Boolean).join(". ")}</Soft>}</View>
      ))}</Fold>}
      {d.departments_added.length > 0 && <T>New departments: {d.departments_added.join(", ")}</T>}
      {d.fields_added.map((f) => <T key={f.field_id}>New question: {f.prompt}</T>)}
      {d.fields_changed.map((f) => <T key={f.field_id}>Changed question: {f.new.prompt}</T>)}
      {d.fields_removed.map((f) => <T key={f}>Removed question: {words(f)}</T>)}
      {p.open_cases.length > 0 && <Fold title="Open cases"><Cases rows={p.open_cases} onOpen={onOpen} /></Fold>}
    </View>
  );
}

function Version({ version, onOpen }: { version: number; onOpen: (id: string) => void }) {
  const { data: v, failed, reload } = useLoad(() => staff.policyVersion(version));
  const Part = ({ title, children }: { title: string; children: ReactNode }) => <Fold title={title}>{children}</Fold>;
  return (
    <ListState data={v && [v]} failed={failed} reload={() => void reload()} empty="">
      {v && (
        <>
          <Cases rows={v.case_changes} onOpen={onOpen} />
          <Part title={`All ${v.categories.length} categories`}>{v.categories.map((c) => <View key={c.category_id}><Bold>{c.category_id} {c.name}</Bold><T size={15}>{c.department}, {c.sla_days} days, {c.rework_sla_days} for rework</T>{c.required_fields.length > 0 && <Soft>{c.required_fields.map(words).join(", ")}</Soft>}</View>)}</Part>
          {v.local_rules.length > 0 && <Part title={`All ${v.local_rules.length} local rules`}>{v.local_rules.map((r) => <T key={r.category_id + r.taluka} size={15}>{r.category_id}, {r.taluka}: {r.department}, {r.sla_days} days{r.require_review && ", a person must review"}</T>)}</Part>}
        </>
      )}
    </ListState>
  );
}

/** Change the rules while the app runs: check an update, see what it does, apply it. */
export function Policy({ onOpen, version, onChanged }: { onOpen: (id: string) => void; version: number; onChanged: () => void }) {
  const { data: now, failed, reload } = useLoad(staff.policy, version);
  const [source, setSource] = useState<PolicySource | null>(null);
  const [number, setNumber] = useState("");
  const [files, setFiles] = useState<{ uri: string; name: string }[]>([]);
  const [checked, setChecked] = useState<PolicyChecked | null>(null);
  const [done, setDone] = useState<PolicyApplied | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<number | null>(null);

  async function pick() {
    setError(null);
    try {
      const r = await File.pickFileAsync({ multipleFiles: true });
      if (!r.canceled) { setFiles(r.result.map((f) => ({ uri: f.uri, name: f.name }))); setChecked(null); setDone(null); }
    } catch { setError("The files could not be opened."); }
  }
  async function check(from: PolicySource) {
    setBusy(true); setError(null); setDone(null); setChecked(null); setSource(from);
    try { setChecked(await staff.policyPreview(from)); } catch (e) { setError(failure(e)); } finally { setBusy(false); }
  }
  async function apply() {
    if (!source) return;
    setBusy(true); setError(null);
    try { setDone(await staff.policyApply(source)); setChecked(null); onChanged(); } catch (e) {
      setError(e instanceof ApiError ? failure(e) : "No answer from the server. Look at the active version before you try again; sending the same update twice is safe.");
    } finally { setBusy(false); void reload(); }
  }
  return (
    <>
      <Head title="Policy" note="Departments, days to resolve, mandatory questions and local rules. An update takes effect at once for new complaints and open cases." />
      <ListState data={now && [now]} failed={failed} reload={() => void reload()} empty="">
        {now && (
          <>
            <Section title={`V${now.active} is in force`}><Soft>{now.counts.categories} categories, {now.counts.departments} departments, {now.counts.local_rules} local rules, {now.counts.fields} questions. {now.cache.kind === "redis" ? "Shared cache: Redis." : "Cached in this server's memory."}</Soft></Section>
            <Section title="Send an update">
              {Platform.OS !== "web" && (
                <>
                  <Field label="Version" keyboardType="number-pad" value={number || String(now.next)} onChangeText={(v) => setNumber(v.replace(/\D/g, "").slice(0, 4))} />
                  <Button kind="quiet" icon="document-outline" label={files.length ? `${files.length} files chosen` : "Choose the four CSV files"} onPress={() => void pick()} />
                  {files.length > 0 && <Soft>{files.map((f) => f.name).join(", ")}</Soft>}
                  <Button label="Check update" disabled={busy || !files.length} onPress={() => void check({ version: Number(number || now.next), files })} />
                </>
              )}
              {now.supplied.length > 0 && <><Bold>Or check one of the supplied updates</Bold><Row>{now.supplied.map((v) => <Chip key={v.name} label={`${v.broken_example ? `Broken V${v.version}: ${words(v.name.split("/")[1].replace(".csv", ""))}` : v.name}${v.applied ? " (applied)" : ""}`} on={source !== null && "supplied" in source && source.supplied === v.name} onPress={() => { if (!busy) void check({ supplied: v.name }); }} />)}</Row></>}
              {busy && <Bold>Working…</Bold>}
              {error && <Notice text={error} />}
              {checked?.result === "rejected" && <><Notice text={`This update cannot be applied. V${checked.active} stays in force and nothing was changed.`} />{checked.problems.map((p: PolicyProblem, i) => <View key={i}><Bold>{p.message}</Bold><Soft>{[p.file, p.row && `row ${p.row}`, p.column].filter(Boolean).join(", ")}</Soft></View>)}</>}
              {(checked?.result === "duplicate" || done?.result === "duplicate") && <Notice kind="info" text={`V${(checked ?? done)!.version} was already applied. Nothing was done a second time.`} />}
              {checked?.result === "valid" && <><Preview p={checked} onOpen={onOpen} /><Button label={`Apply V${checked.version} now`} disabled={busy} onPress={() => void apply()} /></>}
              {done?.result === "applied" && <Notice kind="info" icon="checkmark" text={`V${done.version} is in force. ${done.cases_changed} open ${done.cases_changed === 1 ? "case was" : "cases were"} updated.`} />}
            </Section>
            <Section title="Versions">
              {now.versions.map((v) => (
                <View key={v.version} style={{ gap: 6 }}><Bold>V{v.version}{v.active && " (in force)"}</Bold><Soft>{when(v.applied_at)}, {v.applied_by}{v.summary.cases_changed != null && `, ${v.summary.cases_changed} open cases updated`}</Soft>
                  <LinkButton label={open === v.version ? `Close V${v.version}` : `Look inside V${v.version}`} onPress={() => setOpen(open === v.version ? null : v.version)} />{open === v.version && <Version version={v.version} onOpen={onOpen} />}</View>
              ))}
            </Section>
            {now.attempts.length > 0 && <Card><Fold title="Everything that was sent">{now.attempts.map((a) => <View key={a.id}><T tone={a.result === "rejected" ? color.red : color.ink}>V{a.version}: {{ applied: "applied", rejected: "rejected", duplicate: "already applied" }[a.result]}</T><Soft>{when(a.at)}, {a.by}{a.result === "rejected" && a.problems[0] && `. ${a.problems[0].message}`}</Soft></View>)}</Fold></Card>}
          </>
        )}
      </ListState>
    </>
  );
}

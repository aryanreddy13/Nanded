import { useState, type ReactNode } from "react";
import { ApiError, api, type PolicyApplied, type PolicyChecked, type PolicyOverview, type PolicyProblem, type PolicySource, type PolicyVersionDetail } from "../../api/client";
import { Icon } from "../../components/Icon";
import { useLoad } from "../../utils/useLoad";
import { CaseLink, ListState, PageHead } from "./ui";

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const name = (id: string) => id.replace(/_/g, " ");
const RESULT = { applied: "Applied", rejected: "Rejected", duplicate: "Already applied" } as const;

const Table = ({ head, children }: { head: string[]; children: ReactNode }) => (
  <div className="overflow-x-auto">
    <table className="w-full text-left">
      <thead><tr className="border-b border-line text-xs text-soft">{head.map((h) => <th key={h} className="py-2 pr-5 font-medium whitespace-nowrap">{h}</th>)}</tr></thead>
      <tbody>{children}</tbody>
    </table>
  </div>
);
const Row = ({ cells }: { cells: ReactNode[] }) => <tr className="border-b border-line align-top last:border-0">{cells.map((c, i) => <td key={i} className="py-2.5 pr-5">{c}</td>)}</tr>;

/** What it was and what it becomes; only the value when nothing changes. */
function Change({ from, to }: { from: ReactNode; to: ReactNode }) {
  if (from === to || from == null) return <>{to ?? "None"}</>;
  return <span><s className="text-soft"><span className="sr-only">was </span>{from}</s> <span aria-hidden="true">→</span> <strong className="font-semibold">{to ?? "None"}</strong></span>;
}

function Problems({ list }: { list: PolicyProblem[] }) {
  return (
    <Table head={["File", "Row", "Column", "What is wrong"]}>
      {list.map((p, i) => <Row key={i} cells={[p.file, p.row ?? "", p.column ?? "", <strong key="m" className="font-semibold">{p.message}</strong>]} />)}
    </Table>
  );
}

function Preview({ p }: { p: Extract<PolicyChecked, { result: "valid" }> }) {
  const [all, setAll] = useState(false);
  const d = p.differences;
  const cats = all ? d.categories : d.categories.slice(0, 8);
  const facts = [
    `${d.categories.length} categories change`,
    `${d.departments_added.length} new departments`,
    `${d.fields_added.length} new questions`,
    `${d.local_rules.added} local rules added, ${d.local_rules.changed} changed, ${d.local_rules.removed} removed`,
  ];
  return (
    <div className="mt-6 space-y-8">
      <p role="status" className="flex gap-2.5 rounded-xl bg-road-tint p-4 font-semibold text-road-deep"><Icon name="check" /><span>V{p.version} is valid. {p.open_cases_total} open {p.open_cases_total === 1 ? "case" : "cases"} would change.</span></p>
      {p.warnings.map((w) => <p key={w} className="rounded-xl bg-marigold-tint p-4 font-medium">{w}</p>)}
      <ul className="flex flex-wrap gap-x-8 gap-y-1 text-soft">{facts.map((f) => <li key={f}>{f}</li>)}</ul>
      {d.categories.length > 0 && (
        <section>
          <h4 className="mb-2 font-bold">Categories</h4>
          <Table head={["Category", "Department", "Days to resolve", "Days for rework", "Mandatory questions"]}>
            {cats.map((c) => (
              <Row key={c.category_id} cells={[
                <span key="n"><strong className="font-semibold">{c.category_id}</strong> {c.name}{c.new && <span className="text-road"> (new)</span>}</span>,
                <Change key="d" from={c.department[0]} to={c.department[1]} />,
                <Change key="s" from={c.sla_days[0]} to={c.sla_days[1]} />,
                <Change key="r" from={c.rework_sla_days[0]} to={c.rework_sla_days[1]} />,
                <span key="f">
                  {c.fields_added.length > 0 && <span className="block">Added: {c.fields_added.map(name).join(", ")}</span>}
                  {c.fields_removed.length > 0 && <span className="block">Removed: {c.fields_removed.map(name).join(", ")}</span>}
                  {!c.fields_added.length && !c.fields_removed.length && <span className="text-soft">No change</span>}
                </span>]} />
            ))}
          </Table>
          {d.categories.length > 8 && <button type="button" className="link mt-2" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${d.categories.length}`}</button>}
        </section>
      )}
      {d.departments_added.length > 0 && <section><h4 className="mb-1 font-bold">New departments</h4><p>{d.departments_added.join(", ")}</p></section>}
      {(d.fields_added.length > 0 || d.fields_changed.length > 0 || d.fields_removed.length > 0) && (
        <section>
          <h4 className="mb-1 font-bold">Questions</h4>
          <ul className="space-y-1">
            {d.fields_added.map((f) => <li key={f.field_id}>New: {f.prompt} <span className="text-soft">({f.type})</span></li>)}
            {d.fields_changed.map((f) => <li key={f.field_id}>Changed: {f.new.prompt} <span className="text-soft">({limits(f.old)} becomes {limits(f.new)})</span></li>)}
            {d.fields_removed.map((f) => <li key={f}>Removed: {name(f)}</li>)}
          </ul>
        </section>
      )}
      {p.open_cases.length > 0 && <section><h4 className="mb-2 font-bold">Open cases</h4><Cases rows={p.open_cases} /></section>}
    </div>
  );
}

const limits = (f: { type: string; low: number | null; high: number | null; options: string[] }) => (f.type === "integer" ? `${f.low} to ${f.high}` : f.options.length ? f.options.join(", ") : f.type);

function Cases({ rows, onOpen }: { rows: { grievance_id: string; department: (string | null)[]; due_at: string[]; asks: string[] }[]; onOpen?: (id: string) => void }) {
  return (
    <Table head={["Case", "Department", "Due", "Asked of the citizen"]}>
      {rows.map((c) => (
        <Row key={c.grievance_id} cells={[
          <CaseLink key="i" id={c.grievance_id} onOpen={onOpen} />, <Change key="d" from={c.department[0]} to={c.department[1]} />,
          <Change key="t" from={day(c.due_at[0])} to={day(c.due_at[1])} />, c.asks.map(name).join(", ") || <span key="n" className="text-soft">Nothing new</span>]} />
      ))}
    </Table>
  );
}

function Version({ version, onOpen }: { version: number; onOpen: (id: string) => void }) {
  const { data, failed, reload } = useLoad<PolicyVersionDetail[]>(() => api.policyVersion(version).then((v) => [v]));
  const v = data?.[0];
  return (
    <div className="mt-6">
      <ListState data={data} failed={failed} reload={() => void reload()} empty="">
        {v && (
          <div className="space-y-6">
            <h3 className="text-[1.25rem] font-bold">V{v.version}, applied {when(v.applied_at)} by {v.applied_by}</h3>
            {v.case_changes.length > 0 && <Cases rows={v.case_changes} onOpen={onOpen} />}
            <details>
              <summary className="link cursor-pointer">All {v.categories.length} categories</summary>
              <div className="mt-3"><Table head={["Category", "Department", "Days", "Days for rework", "Mandatory questions"]}>
                {v.categories.map((c) => <Row key={c.category_id} cells={[`${c.category_id} ${c.name}`, c.department, c.sla_days, c.rework_sla_days, c.required_fields.map(name).join(", ")]} />)}
              </Table></div>
            </details>
            {v.local_rules.length > 0 && (
              <details>
                <summary className="link cursor-pointer">All {v.local_rules.length} local rules</summary>
                <div className="mt-3"><Table head={["Category", "Taluka", "Department", "Days", "Review"]}>
                  {v.local_rules.map((r) => <Row key={r.category_id + r.taluka} cells={[r.category_id, r.taluka, r.department, r.sla_days, r.require_review ? "A person must review" : ""]} />)}
                </Table></div>
              </details>
            )}
          </div>
        )}
      </ListState>
    </div>
  );
}

/** Change the rules while the app runs: check an update, see what it does, apply it. */
export function Policy({ onOpen, onChanged }: { onOpen: (id: string) => void; onChanged?: () => void }) {
  const { data, failed, reload } = useLoad<PolicyOverview[]>(() => api.policy().then((p) => [p]));
  const now = data?.[0];
  const [source, setSource] = useState<PolicySource | null>(null);
  const [version, setVersion] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [checked, setChecked] = useState<PolicyChecked | null>(null);
  const [done, setDone] = useState<PolicyApplied | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<number | null>(null);

  async function check(from: PolicySource) {
    setBusy(true); setError(null); setDone(null); setChecked(null); setSource(from);
    try { setChecked(await api.policyPreview(from)); } catch (e) { setError(e instanceof ApiError ? e.message : "The update could not be checked. Try again."); } finally { setBusy(false); }
  }

  async function apply() {
    if (!source) return;
    setBusy(true); setError(null);
    try {
      setDone(await api.policyApply(source));
      setChecked(null);
      onChanged?.();
    } catch (e) {
      const d = e instanceof ApiError ? (e.detail as { problems?: PolicyProblem[]; active?: number } | null) : null;
      if (d?.problems) setChecked({ result: "rejected", version: checked?.version ?? 0, active: d.active ?? 0, problems: d.problems });
      else setError(e instanceof ApiError ? e.message : "No answer from the server. Look at the active version before you try again; sending the same update twice is safe.");
    } finally { setBusy(false); void reload(); }
  }

  return (
    <section>
      <PageHead title="Policy" note="Departments, days to resolve, mandatory questions and local rules. An update takes effect at once for new complaints and open cases, without a restart." />
      <ListState data={data} failed={failed} reload={() => void reload()} empty="">
        {now && (
          <div className="space-y-6">
            <div className="sheet p-5 md:p-7">
              <p className="text-[1.75rem] leading-tight font-bold">V{now.active} is in force</p>
              <p className="mt-1 text-soft">{now.counts.categories} categories, {now.counts.departments} departments, {now.counts.local_rules} local rules, {now.counts.fields} questions.{" "}
                {now.cache.kind === "redis" ? "Shared cache: Redis." : "Cached in this server's memory."}</p>
            </div>

            <div className="sheet p-5 md:p-7">
              <h3 className="text-[1.25rem] font-bold">Send an update</h3>
              <form className="mt-4 flex flex-wrap items-end gap-4" onSubmit={(e) => { e.preventDefault(); void check({ version: Number(version || now.next), files }); }}>
                <label className="font-medium">Version
                  <input className="field mt-1 w-28" inputMode="numeric" value={version || String(now.next)} onChange={(e) => setVersion(e.target.value.replace(/\D/g, "").slice(0, 4))} />
                </label>
                <label className="min-w-56 flex-1 font-medium">The four CSV files
                  <input className="field mt-1" type="file" multiple accept=".csv" onChange={(e) => { setFiles(Array.from(e.target.files ?? [])); setChecked(null); setDone(null); }} />
                </label>
                <button type="submit" className="btn btn-primary" disabled={busy || files.length === 0}>Check update</button>
              </form>
              {now.supplied.length > 0 && (
                <div className="mt-6 border-t border-line pt-5">
                  <p className="font-medium">Or check one of the supplied updates</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {now.supplied.map((s) => (
                      <button key={s.name} type="button" className="btn btn-quiet btn-sm" disabled={busy} aria-pressed={source !== null && "supplied" in source && source.supplied === s.name} onClick={() => void check({ supplied: s.name })}>
                        {s.broken_example ? `Broken V${s.version}: ${name(s.name.split("/")[1].replace(".csv", ""))}` : s.name}{s.applied ? " (applied)" : s.broken_example ? "" : s.version === now.next ? " (next)" : s.version > now.next ? ` (after V${s.version - 1})` : ""}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {error && <p role="alert" className="mt-6 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
              {checked?.result === "rejected" && (
                <div className="mt-6">
                  <p role="alert" className="mb-3 rounded-xl bg-red-tint p-4 font-semibold text-[#8f1c13]">This update cannot be applied. V{checked.active} stays in force and nothing was changed.</p>
                  <Problems list={checked.problems} />
                </div>
              )}
              {(checked?.result === "duplicate" || done?.result === "duplicate") && <p role="status" className="mt-6 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">V{(checked ?? done)!.version} was already applied. Nothing was done a second time.</p>}
              {checked?.result === "valid" && <Preview p={checked} />}
              {(checked?.result === "valid" || checked?.result === "duplicate" || checked?.result === "rejected") && (
                <button type="button" className={`btn mt-6 ${checked.result === "valid" ? "btn-primary" : "btn-quiet"}`} disabled={busy} onClick={() => void apply()}>
                  {checked.result === "valid" ? `Apply V${checked.version} now` : "Try to apply it"}
                </button>
              )}
              {done?.result === "applied" && <p role="status" className="mt-6 flex gap-2.5 rounded-xl bg-road-tint p-4 font-semibold text-road-deep"><Icon name="check" /><span>V{done.version} is in force. {done.cases_changed} open {done.cases_changed === 1 ? "case was" : "cases were"} updated.</span></p>}
              {done?.result === "applied" && !!done.open_cases?.length && <div className="mt-6"><Cases rows={done.open_cases} onOpen={onOpen} /></div>}
              {busy && <p role="status" className="waiting mt-6 font-medium">Working…</p>}
            </div>

            <div className="sheet p-5 md:p-7">
              <h3 className="mb-3 text-[1.25rem] font-bold">Versions</h3>
              <Table head={["Version", "Applied", "By", "Open cases updated", ""]}>
                {now.versions.map((v) => (
                  <Row key={v.version} cells={[<strong key="v" className="font-semibold">V{v.version}{v.active && " (in force)"}</strong>, when(v.applied_at), v.applied_by, v.summary.cases_changed ?? "",
                    <button key="o" type="button" className="link" aria-expanded={open === v.version} onClick={() => setOpen(open === v.version ? null : v.version)}>{open === v.version ? "Close" : "Look inside"}</button>]} />
                ))}
              </Table>
              {open !== null && <Version key={open} version={open} onOpen={onOpen} />}
            </div>

            {now.attempts.length > 0 && (
              <div className="sheet p-5 md:p-7">
                <h3 className="mb-3 text-[1.25rem] font-bold">Everything that was sent</h3>
                <Table head={["When", "Version", "By", "Result"]}>
                  {now.attempts.map((a) => (
                    <Row key={a.id} cells={[<span key="w" className="whitespace-nowrap">{when(a.at)}</span>, `V${a.version}`, <span key="b" className="whitespace-nowrap">{a.by}</span>, <span key="r"><strong className={`font-semibold ${a.result === "rejected" ? "text-red-600" : ""}`}>{RESULT[a.result]}</strong>
                      {a.result === "rejected" && a.problems[0] && <span className="block">{a.problems[0].file}{a.problems[0].row ? `, row ${a.problems[0].row}` : ""}: {a.problems[0].message}</span>}</span>]} />
                  ))}
                </Table>
              </div>
            )}
          </div>
        )}
      </ListState>
    </section>
  );
}

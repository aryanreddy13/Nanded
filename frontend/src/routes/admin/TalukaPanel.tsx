import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, api, type TalukaCase, type TalukaDepartmentDetail, type TalukaLinkDetail, type TalukaTask } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { Icon } from "../../components/Icon";
import { t, type Key } from "../../i18n";
import { TIES } from "../../utils/orbits";
import { sentence, statusName } from "./ui";

export type Picked = { kind: "department" | "link"; id: string };
const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" });
const taskState = (s: string) => t("en", `task_${s}` as Key) ?? sentence(s);
const many = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** What stands behind a department or a link. It lies beside the map, which stays as it is. */
export function TalukaPanel({ sample, picked, scope, version, onPick, onClose, onOpen }: {
  /** Made-up details instead of the server's, while the map shows the sample. */
  sample?: { department: (id: string) => TalukaDepartmentDetail; link: (id: string) => TalukaLinkDetail };
  picked: Picked; scope: { taluka?: string; days?: number }; version: number; onPick: (p: Picked) => void; onClose: () => void; onOpen: (gid: string) => void;
}) {
  const [dep, setDep] = useState<TalukaDepartmentDetail | null>(() => (sample && picked.kind === "department" ? sample.department(picked.id) : null));
  const [link, setLink] = useState<TalukaLinkDetail | null>(() => (sample && picked.kind === "link" ? sample.link(picked.id) : null));
  const [err, setErr] = useState<string | null>(null);
  const box = useRef<HTMLElement | null>(null), close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    if (sample) return;
    let on = true;
    const bad = (e: unknown) => { if (on) setErr(e instanceof ApiError ? e.message : "This could not be loaded. Close it and try again."); };
    if (picked.kind === "department") api.talukaDepartment(picked.id, scope).then((d) => { if (on) { setDep(d); setErr(null); } }).catch(bad);
    else api.talukaLink(picked.id, scope).then((d) => { if (on) { setLink(d); setErr(null); } }).catch(bad);
    return () => { on = false; };
  }, [picked, scope, version]);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    box.current?.focus({ preventScroll: true });
    const key = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector("[aria-modal=true]")) close.current(); };
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); before?.focus?.({ preventScroll: true }); };
  }, []);

  const title = picked.kind === "department" ? dep?.name : link && TIES[link.type].name;
  return (
    <aside ref={box} tabIndex={-1} role="dialog" aria-label={title ?? "Loading"} className="drawer fixed inset-y-0 right-0 z-30 w-full max-w-md overflow-y-auto overscroll-contain bg-white text-sm shadow-2xl outline-none">
      <header className="sticky top-0 z-10 flex items-center justify-between gap-4 bg-marigold px-5 py-3">
        <h3 className="text-[1.25rem] leading-tight font-bold">{title ?? "Loading…"}</h3>
        <button type="button" onClick={onClose} aria-label="Close panel" className="btn size-11 min-h-0 p-0 hover:bg-marigold-deep"><Icon name="close" size={24} /></button>
      </header>
      <div className="px-5 pt-4 pb-10">
        {sample && <p className="mb-4 rounded-xl bg-marigold-tint p-3 font-semibold">Sample data, not your records.</p>}
        {err && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{err}</p>}
        {!err && !dep && !link && <div aria-hidden="true" className="skeleton h-40" />}
        {!err && dep && <Department d={dep} onPick={onPick} onOpen={onOpen} />}
        {!err && link && <Connection d={link} onPick={onPick} onOpen={onOpen} />}
      </div>
    </aside>
  );
}

const Part = ({ title, children }: { title: string; children: ReactNode }) => <section className="mt-5 border-t border-line pt-4"><h4 className="mb-2 font-bold">{title}</h4>{children}</section>;
const Fact = ({ name, children }: { name: string; children: ReactNode }) => <div><dt className="text-xs text-soft">{name}</dt><dd className="font-semibold">{children}</dd></div>;

/** A list that shows its first entries and the rest on demand. */
function Few({ items, first = 5 }: { items: ReactNode[]; first?: number }) {
  const [all, setAll] = useState(false);
  return (
    <>
      <ul className="space-y-2">{(all ? items : items.slice(0, first)).map((x, i) => <li key={i}>{x}</li>)}</ul>
      {!all && items.length > first && <button type="button" className="link mt-2" onClick={() => setAll(true)}>Show {items.length - first} more</button>}
    </>
  );
}
const Open = ({ id, onOpen }: { id: string; onOpen: (gid: string) => void }) => <button type="button" className="link whitespace-nowrap" onClick={() => onOpen(id)}>{id}</button>;
const caseRow = (onOpen: (gid: string) => void) => (c: TalukaCase) => (
  <><Open id={c.grievance_id} onOpen={onOpen} /> {statusName(c.status)}<span className="block text-xs text-soft">{[c.category, c.locality, c.taluka, day(c.submitted_at)].filter(Boolean).join(", ")}</span></>
);
const taskRow = (onOpen: (gid: string) => void) => (x: TalukaTask) => (
  <><button type="button" className="link whitespace-nowrap" onClick={() => onOpen(x.grievance_id)}>{x.task_id}</button> {taskState(x.status)}
    <span className="block text-xs text-soft">{[x.work, `due ${day(x.due_at)}`, x.waits_for.length > 0 && `waits for ${x.waits_for.join(", ")}`].filter(Boolean).join(", ")}</span></>
);

function Department({ d, onPick, onOpen }: { d: TalukaDepartmentDetail; onPick: (p: Picked) => void; onOpen: (gid: string) => void }) {
  const to = (id: string, name: string, count: number) => <><button type="button" className="link text-left" onClick={() => onPick({ kind: "department", id })}>{name}</button> <span className="text-soft">({many(count, "task")})</span></>;
  const links = (types: string[]) => d.links.filter((l) => types.includes(l.type)).map((l) => (
    <button key={l.id} type="button" className="w-full rounded-lg border border-line px-3 py-2 text-left hover:border-road" onClick={() => onPick({ kind: "link", id: l.id })}>
      <span className="font-semibold">{l.other_name}</span>
      <span className="block text-xs text-soft">{TIES[l.type].sign} {TIES[l.type].name}, {l.count} recorded{l.strength !== null && `, strength ${l.strength}`}{l.open > 0 && `, ${l.open} open`}</span>
    </button>
  ));
  const strongest = links(["dependency", "joint", "resource", "history"]), shared = links(["shared"]), moved = links(["handoff"]);
  return (
    <>
      <dl className="grid grid-cols-2 gap-3">
        <Fact name="Connectivity">{d.score === null ? "Too few records" : `${d.score} of 100`}<RecBadge text={d.label} /></Fact>
        <Fact name="Active grievances">{d.active_cases}</Fact>
        <Fact name="Separate incidents">{d.incidents}</Fact>
        <Fact name="Open work with others">{d.pending_tasks.length}</Fact>
      </dl>
      {!d.enough_data && <p className="mt-3 rounded-xl bg-ground p-3 text-soft">A score needs {d.needed} separate incidents in this period; there {d.incidents === 1 ? "is" : "are"} {d.incidents}. The department stands on the outer orbit until then.</p>}
      <Part title="Strongest connections">{strongest.length ? <Few items={strongest} /> : <p className="text-soft">None recorded in this period.</p>}</Part>
      {shared.length > 0 && <Part title="Shared problems"><Few items={shared} /></Part>}
      {moved.length > 0 && <Part title="Repeated hand-offs"><Few items={moved} /></Part>}
      {d.depends_on.length > 0 && <Part title="Waits for"><Few items={d.depends_on.map((x) => to(x.department_id, x.name, x.count))} /></Part>}
      {d.depended_on_by.length > 0 && <Part title="Others wait for it"><Few items={d.depended_on_by.map((x) => to(x.department_id, x.name, x.count))} /></Part>}
      {d.pending_tasks.length > 0 && <Part title="Open tasks with other departments"><Few items={d.pending_tasks.map(taskRow(onOpen))} /></Part>}
      {d.hotspots.length > 0 && <Part title="Recurring places"><Few items={d.hotspots.map((h) => <><strong className="font-semibold">{h.locality}, {h.taluka}</strong> {sentence(h.classification)}<span className="block text-xs text-soft">{h.category}, {many(h.incidents, "separate incident")} in {many(h.reports, "report")}</span></>)} /></Part>}
      {d.cases.length > 0 && <Part title="Active grievances"><Few items={d.cases.map(caseRow(onOpen))} /></Part>}
      {d.recent.length > 0 && <Part title="Recent activity"><Few items={d.recent.map((r) => <><Open id={r.grievance_id} onOpen={onOpen} /> {r.task_id ? `${r.task_id.split("-").pop()}: ${taskState(r.status)}` : statusName(r.status)} <span className="text-soft">{day(r.at)}</span></>)} /></Part>}
    </>
  );
}

function Connection({ d, onPick, onOpen }: { d: TalukaLinkDetail; onPick: (p: Picked) => void; onOpen: (gid: string) => void }) {
  const name = (id: string | null) => d.departments.find((x) => x.department_id === id)?.name ?? id;
  return (
    <>
      <p className="font-medium">{d.why}</p>
      <dl className="mt-4 grid grid-cols-2 gap-3">
        <Fact name="Strength">{d.strength === null ? "Too few records" : `${d.strength} of 100`}<RecBadge text={d.label} /></Fact>
        <Fact name="Recorded">{d.count}</Fact>
        <Fact name="Grievances">{d.reports}{d.solved > 0 && ` (${d.solved} closed)`}</Fact>
        <Fact name="Separate incidents">{d.incidents}</Fact>
        {d.from && <div className="col-span-2"><dt className="text-xs text-soft">{d.type === "dependency" ? "Direction (who waits for whom)" : "Direction"}</dt><dd className="font-semibold">{name(d.from)} → {name(d.to)}{d.both_ways && ", and the other way round"}</dd></div>}
        <Fact name="Last recorded activity">{d.last_at ? day(d.last_at) : "Not known"}</Fact>
      </dl>
      {!d.enough_data && <p className="mt-3 rounded-xl bg-ground p-3 text-soft">There are too few records to say how strong this is. What is listed here did happen{d.type === "history" ? " in the past" : ""}.</p>}
      <Part title={d.departments.length > 2 ? `${d.departments.length} departments involved` : "Departments involved"}>
        {d.departments.length > 2 && <p className="mb-2 text-soft">These cases concern more than two departments at once. Every one that took part is listed.</p>}
        <ul className="space-y-1.5">{d.departments.map((x) => <li key={x.department_id}><button type="button" className="link text-left" onClick={() => onPick({ kind: "department", id: x.department_id })}>{x.name}</button> <span className="text-soft">{x.part}</span></li>)}</ul>
      </Part>
      {d.categories.length > 0 && <Part title="Kinds of problem"><Few items={d.categories.map((c) => <>{c.name} <span className="text-soft">({c.count})</span></>)} /></Part>}
      {d.unresolved.length > 0 && <Part title="Still waiting"><Few items={d.unresolved.map((u) => <><button type="button" className="link" onClick={() => onOpen(u.grievance_id)}>{u.task_id}</button> waits for {u.waits_for}<span className="block text-xs text-soft">{name(u.from)} waits for {name(u.to)}</span></>)} /></Part>}
      {d.tasks.length > 0 && <Part title="Tasks"><Few items={d.tasks.map(taskRow(onOpen))} /></Part>}
      {d.handoffs.length > 0 && <Part title="Hand-offs"><Few items={d.handoffs.map((h) => <>{name(h.from)} → {name(h.to)}: {many(h.count, "time")}, last {day(h.last_at)}</>)} /></Part>}
      {d.assets.length > 0 && <Part title="Connected infrastructure"><Few items={d.assets.map((a) => <>{a.name} <span className="text-soft">({sentence(a.kind)}, {name(a.department_id)})</span></>)} /></Part>}
      {d.past.length > 0 && <Part title="Past cases behind this"><Few items={d.past.map((p) => <>{p.locality}, {p.taluka} <span className="text-soft">{p.dates.map(day).join(" and ")}</span></>)} /></Part>}
      {d.cases.length > 0 && <Part title="Grievances"><Few items={d.cases.map(caseRow(onOpen))} /></Part>}
    </>
  );
}

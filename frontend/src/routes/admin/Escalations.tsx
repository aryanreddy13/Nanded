import { useState } from "react";
import { api, type EscalationBucket, type EscalationFilters, type EscalationList, type EscalationRow, type EscalationTrend } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { ABOVE, countdown, PARTS } from "../../utils/priority";
import { useLoad } from "../../utils/useLoad";
import { Trend } from "./Trend";
import { CaseLink, ListState, PageHead, Priority, sentence, statusName } from "./ui";

const BUCKETS: [EscalationBucket, string][] = [["human", "Human intervention"], ["critical", "Critical"], ["high", "High"], ["overdue", "Overdue"], ["disputed", "Disputed"], ["escalated", "Escalated"]];
const KIND = { original: "Original deadline", rework: "Rework deadline", escalation: "Deadline of this level" } as const;

/** Extension 07: the open cases by their priority, who holds them at which level, and what is missed next. */
export function Escalations({ onOpen, version = 0 }: { onOpen: (id: string) => void; version?: number }) {
  const [filters, setFilters] = useState<EscalationFilters>({});
  const [days, setDays] = useState(30);
  const key = JSON.stringify(filters);
  return (
    <section>
      <PageHead title="Priority and escalation" note="Every open case with its priority, the officer and level that hold it now, and the next deadline. A missed deadline or a dispute hands the case one level up." />
      <Trends key={days} days={days} onDays={setDays} version={version} />
      <Cases key={key} filters={filters} onFilter={setFilters} onOpen={onOpen} version={version} />
    </section>
  );
}

function Trends({ days, onDays, version }: { days: number; onDays: (d: number) => void; version: number }) {
  const { data, failed } = useLoad<EscalationTrend>(() => api.escalationTrends(days), version);
  if (failed && !data) return <p role="alert" className="mb-6 text-soft">The trends could not be loaded.</p>;
  if (!data) return <div aria-hidden="true" className="skeleton mb-6 h-56" />;
  return (
    <div className="mb-6">
      <label className="mb-2 flex w-fit items-center gap-2 text-xs text-soft">Trends of the last
        <select className="field field-sm" value={days} onChange={(e) => onDays(Number(e.target.value))}>{[7, 30, 90, 180].map((d) => <option key={d} value={d}>{d} days</option>)}</select>
      </label>
      <div className="grid gap-4 xl:grid-cols-2">
        <Trend title="Average priority score (0 to 100)" kind="line" max={100} points={data.days.map((d) => ({ day: d.day, value: d.average_score }))} />
        <Trend title="Missed deadlines per day" kind="bar" points={data.days.map((d) => ({ day: d.day, value: d.breaches }))} />
      </div>
    </div>
  );
}

// the last answer stays on screen while another filter is being loaded
let last: EscalationList | null = null;

function Cases({ filters, onFilter, onOpen, version }: { filters: EscalationFilters; onFilter: (f: EscalationFilters) => void; onOpen: (id: string) => void; version: number }) {
  const { data, failed, reload } = useLoad<EscalationList>(() => api.escalations(filters).then((d) => (last = d)), version);
  const frame = data ?? last;
  const pick = (name: keyof EscalationFilters, label: string, options: { id: string; name: string }[]) => (
    <label className="text-xs text-soft">{label}
      <select className="field field-sm mt-1 max-w-52" value={filters[name] ?? ""} onChange={(e) => onFilter({ ...filters, [name]: e.target.value || undefined })}>
        <option value="">All</option>{options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select>
    </label>
  );
  const same = (xs: string[]) => xs.map((x) => ({ id: x, name: sentence(x) }));
  return (
    <>
      {frame && (
        <>
          <div role="group" aria-label="Show" className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            {BUCKETS.map(([id, name]) => {
              const on = filters.bucket === id, n = frame.counts[id];
              return (
                <button key={id} type="button" aria-pressed={on} onClick={() => onFilter({ ...filters, bucket: on ? undefined : id })}
                  className={`rounded-xl border p-3 text-left ${on ? "border-road bg-road-tint shadow-[inset_0_0_0_1px_var(--color-road)]" : "border-line bg-white hover:border-road"}`}>
                  <span className="block text-xs text-soft">{name}</span>
                  <strong className={`text-[1.375rem] leading-tight ${n && (id === "human" || id === "critical") ? "text-red-600" : ""}`}>{n}</strong>
                </button>
              );
            })}
          </div>
          <div className="mb-5 flex flex-wrap items-end gap-3">
            {pick("department", "Department", frame.options.departments.map((d) => ({ id: d.id, name: d.name ?? d.id })))}
            {pick("taluka", "Taluka", frame.options.talukas.map((t) => ({ id: t, name: t })))}
            {pick("severity", "Severity", same(["CRITICAL", "HIGH", "MEDIUM", "LOW"]))}
            {pick("priority", "Priority", same(["CRITICAL", "HIGH", "MEDIUM", "LOW"]))}
            {pick("officer", "Officer", frame.options.officers.map((o) => ({ id: o.id, name: o.name ?? o.id })))}
            {pick("level", "Level", frame.levels.map((l) => ({ id: String(l.level), name: l.name })))}
            {Object.values(filters).some(Boolean) && <button type="button" className="btn btn-quiet btn-sm" onClick={() => onFilter({})}>Clear filters</button>}
          </div>
        </>
      )}
      <ListState data={data?.cases ?? null} failed={failed} reload={() => void reload()} empty="No open case matches.">
        <ul className="space-y-3">{(data?.cases ?? []).map((c) => <Case key={c.grievance_id} c={c} data={data!} onOpen={onOpen} />)}</ul>
        {data && data.total > data.cases.length && <p className="mt-3 text-soft">The first {data.cases.length} of {data.total} are shown. Use the filters for the others.</p>}
      </ListState>
    </>
  );
}

function Case({ c, data, onOpen }: { c: EscalationRow; data: EscalationList; onOpen: (id: string) => void }) {
  const left = c.due_at && !c.waiting_for_citizen ? countdown(c.due_at, data.now) : null;
  const facts = [c.disputes > 0 && `${c.disputes} dispute${c.disputes > 1 ? "s" : ""}`, c.violations > 0 && `${c.violations} missed deadline${c.violations > 1 ? "s" : ""}`, c.escalations > 0 && `handed up ${c.escalations} time${c.escalations > 1 ? "s" : ""}`].filter(Boolean);
  return (
    <li className={`sheet p-5 ${c.human_since ? "shadow-[inset_0_0_0_2px_var(--color-red-600)]" : ""}`}>
      {c.human_since && <p className="mb-3 w-fit rounded bg-red-600 px-2 py-0.5 text-xs font-semibold text-white">Critical: human intervention required, {data.authority}</p>}
      <div className="grid gap-x-8 gap-y-3 md:grid-cols-[1.3fr_1fr_1fr]">
        <div className="min-w-0">
          <p><CaseLink id={c.grievance_id} onOpen={onOpen} /> <span className="font-medium">{statusName(c.status)}</span></p>
          <p className="break-words">{c.category_name ?? "Confidential"}</p>
          <p className="text-soft">{[c.department_name, c.taluka].filter(Boolean).join(", ")}</p>
        </div>
        <div>
          <p className="font-semibold">{c.level_name}</p>
          <p className="text-soft">{c.officer_name ? `${c.officer_name}, ${c.officer_id}` : c.officer_id ?? "Nobody yet"}</p>
          {facts.length > 0 && <p className="text-soft">{facts.join(", ")}</p>}
        </div>
        <div>
          {c.waiting_for_citizen ? <p className="font-medium">Waiting for the citizen's answer</p>
            : left && c.due_kind && <><p className={`font-semibold ${left.late ? "text-red-600" : ""}`}>{left.text}</p><p className="text-soft">{KIND[c.due_kind]}</p></>}
          <Priority level={c.priority} score={c.score === null ? undefined : `${c.score}`} />
          {c.score !== null && c.previous_score !== null && c.previous_score !== c.score && <span className="text-xs text-soft"> was {c.previous_score}</span>}
        </div>
      </div>
      {c.components && <details className="mt-3"><summary className="cursor-pointer text-soft">How the score is made up<RecBadge text={data.label} /></summary><Breakdown components={c.components} weights={data.weights} /></details>}
    </li>
  );
}

/** Each part with its own points out of 100 and what it adds to the score. */
export function Breakdown({ components, weights }: { components: EscalationRow["components"] & object; weights: EscalationList["weights"] }) {
  return (
    <>
    <ul className="mt-2 grid gap-x-8 gap-y-1.5 sm:grid-cols-2">
      {PARTS.map(([k, name]) => (
        <li key={k}>
          <div className="flex justify-between gap-3 text-xs"><span>{name} <span className="text-soft">({Math.round(weights[k] * 100)}%)</span></span><span><strong>{Math.round(components[k])}</strong> <span className="text-soft">adds {(components[k] * weights[k]).toFixed(1)}</span></span></div>
          <div aria-hidden="true" className="mt-0.5 h-1.5 rounded-full bg-line"><div className="h-full rounded-full bg-road" style={{ width: `${Math.min(100, components[k])}%` }} /></div>
        </li>
      ))}
    </ul>
    <p className="mt-2 max-w-[70ch] text-xs text-soft">{ABOVE}</p>
    </>
  );
}

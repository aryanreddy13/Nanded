import type { ReactNode } from "react";
import { People } from "../../components/SameProblem";
import { t, type Key } from "../../i18n";

/** Officer-facing names for the codes the server sends. */
export const statusName = (s: string) => t("en", `st_${s}` as Key) ?? s;
export const sentence = (s: string) => s.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());

const LEVEL: Record<string, number> = { LOW: 1, MEDIUM: 2, HIGH: 3, CRITICAL: 4 };
const TONE = ["", "bg-road", "bg-[#a07400]", "bg-orange-600", "bg-red-600"];

/** Priority as a four-step gauge plus its name, so it never depends on colour alone. */
export function Priority({ level, score, title }: { level: string; score?: string; title?: string }) {
  const n = LEVEL[level.toUpperCase()] ?? 1;
  return (
    <span title={title} className="inline-flex items-center gap-2 whitespace-nowrap">
      <span aria-hidden="true" className="flex items-end gap-[3px]">
        {[1, 2, 3, 4].map((i) => <span key={i} style={{ height: 4 + i * 3 }} className={`w-1 rounded-[1px] ${i <= n ? TONE[n] : "bg-line"}`} />)}
      </span>
      <span className={n > 2 ? "font-semibold" : ""}>{sentence(level)}</span>{" "}
      {score && <span className="text-soft">{score}</span>}
    </span>
  );
}

export function PageHead({ title, note, children }: { title: ReactNode; note?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
      <div>
        <h2 className="text-[1.75rem] leading-tight font-bold">{title}</h2>
        {note && <p className="mt-0.5 max-w-[70ch] text-soft">{note}</p>}
      </div>
      {children}
    </div>
  );
}

/** Loading, failed and empty states for a list; shows the list itself once there is something in it. */
export function ListState({ data, failed, reload, empty, children }: {
  data: unknown[] | null; failed: boolean; reload: () => void; empty: ReactNode; children: ReactNode;
}) {
  if (failed) {
    return (
      <div role="alert" className="rounded-xl bg-red-tint p-5">
        <p className="mb-3 font-semibold">This list could not be loaded.</p>
        <button type="button" onClick={reload} className="btn btn-quiet btn-sm">Try again</button>
      </div>
    );
  }
  if (!data) return <div aria-hidden="true" className="space-y-3">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-16" />)}</div>;
  if (data.length === 0) return <p className="rounded-xl bg-road-tint p-5 text-road-deep">{empty}</p>;
  return children;
}

/** A case number; with `people`, how many citizens reported it stands above. */
export const CaseLink = ({ id, onOpen, people }: { id: string; onOpen?: (id: string) => void; people?: number | null }) =>
  people ? <span className="inline-block align-bottom"><People n={people} lang="en" small /><CaseLink id={id} onOpen={onOpen} /></span> : onOpen ? <button type="button" onClick={() => onOpen(id)} className="link whitespace-nowrap">{id}</button> : <span className="font-semibold">{id}</span>;

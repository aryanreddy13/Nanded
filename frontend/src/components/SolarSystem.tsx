import type { Lang } from "../api/client";
import { t, type Key } from "../i18n";
import { LOOK, SIZE, SUN, solar, type SolarTask } from "../utils/solar";

export interface SolarItem extends SolarTask { name: string; waiting: string[] }

/** The case as a sun and its departments as planets; an arrow leads from a task to the one that waits for it. The list
 *  below the picture says the same in words, so nothing depends on seeing it. */
export function SolarSystem({ items, caseId, lang, picked, onPick }: {
  items: SolarItem[]; caseId: string; lang: Lang; picked?: number | null; onPick?: (n: number) => void;
}) {
  const { rings, planets, links } = solar(items);
  const C = SIZE / 2;
  const state = (s: string) => t(lang, `task_${s}` as Key) ?? s;
  return (
    <div className="on-dark overflow-hidden rounded-2xl bg-road-deep px-2 py-4 text-white sm:px-28">
      <div className="relative mx-auto aspect-square w-full max-w-[25rem]">
        <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className="h-full w-full" role="img"
          aria-label={`${caseId}. ${items.map((i) => `${i.number} ${i.name}: ${state(i.status)}${i.waiting.length ? `, ${t(lang, "waitsFor")} ${i.waiting.join(", ")}` : ""}`).join(". ")}`}>
          {rings.map((r) => <circle key={r} cx={C} cy={C} r={r} fill="none" stroke="#ffffff" strokeOpacity={0.16} />)}
          <circle cx={C} cy={C} r={SUN + 9} fill="#ffc526" fillOpacity={0.16} />
          <circle cx={C} cy={C} r={SUN} fill="#ffc526" />
          <text x={C} y={C - 1} textAnchor="middle" fontSize={13} fontWeight={700} fill="#10231c">{caseId.split("-").slice(-1)[0]}</text>
          <text x={C} y={C + 13} textAnchor="middle" fontSize={10} fill="#10231c">{caseId.split("-").slice(0, -1).join("-")}</text>
          {links.map((l) => (
            <g key={`${l.from}-${l.to}`} data-testid={`arrow-${l.from}-${l.to}`} stroke={l.met ? "#5fd39b" : "#ffc526"} fill={l.met ? "#5fd39b" : "#ffc526"}>
              <path d={l.path} fill="none" strokeWidth={2.5} strokeDasharray={l.met ? undefined : "7 5"} />
              <polygon points={l.head} strokeWidth={0} />
            </g>
          ))}
          {planets.map(({ task: p, x, y, r }) => {
            const look = LOOK[p.status] ?? LOOK.READY;
            return (
              <g key={p.number} data-testid={`planet-${p.number}`} onClick={onPick && (() => onPick(p.number))} className={onPick && "cursor-pointer"}>
                {p.status === "ESCALATED" && <><circle cx={x} cy={y} r={r + 13} fill="#ff8a7d" fillOpacity={0.22} /><circle cx={x} cy={y} r={r + 8} fill="none" stroke="#ff8a7d" strokeWidth={3} /></>}
                {picked === p.number && p.status !== "ESCALATED" && <circle cx={x} cy={y} r={r + 6} fill="none" stroke="#ffc526" strokeWidth={2.5} />}
                <circle cx={x} cy={y} r={r} fill={look.fill} stroke="#ffffff" strokeWidth={look.dashed ? 2 : 0} strokeDasharray={look.dashed ? "4 3" : undefined} />
                <text x={x} y={y + 1} textAnchor="middle" fontSize={p.primary ? 18 : 16} fontWeight={700} fill={look.ink}>{p.number}</text>
                <text x={x} y={y + 14} textAnchor="middle" fontSize={11} fontWeight={700} fill={look.ink}>{look.sign}</text>
              </g>
            );
          })}
        </svg>
        {/* names beside the planets where there is room; the list has them everywhere */}
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 hidden sm:block">
          {planets.map(({ task: p, x, y, r }) => {
            const side = Math.abs(x - C) < 30 ? "mid" : x > C ? "right" : "left";
            const off = r + (p.status === "ESCALATED" ? 18 : 9);
            return (
              <span key={p.number} className={`absolute w-28 text-xs leading-tight font-medium ${side === "left" ? "text-right" : ""}`}
                style={{ left: `${((side === "left" ? x - off : x + off) / SIZE) * 100}%`, top: `${(y / SIZE) * 100}%`, transform: `translate(${side === "left" ? "-100%" : "0"}, -50%)` }}>
                {p.name}
              </span>
            );
          })}
        </div>
      </div>
    </div>
  );
}

/** The state of a task: sign, colour and words. */
export function TaskState({ status, lang }: { status: string; lang: Lang }) {
  const look = LOOK[status] ?? LOOK.READY;
  return (
    <span className={`inline-flex items-center gap-2 ${status === "ESCALATED" ? "font-semibold text-red-600" : "font-medium"}`}>
      <span aria-hidden="true" className="grid size-6 shrink-0 place-items-center rounded-full text-[0.625rem] font-bold"
        style={{ background: look.fill, color: look.ink, boxShadow: "inset 0 0 0 1px rgb(16 35 28 / 0.35)" }}>{look.sign}</span>
      {t(lang, `task_${status}` as Key) ?? status}
    </span>
  );
}

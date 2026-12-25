import type { CSSProperties } from "react";
import type { Lang } from "../api/client";
import { t, type Key } from "../i18n";
import { Car } from "./Bridge";
import { Icon } from "./Icon";
import { Stone } from "./Stone";

const STAGE: Record<string, number> = { SUBMITTED: 0, HUMAN_REVIEW: 0, ASSIGNED: 1, IN_PROGRESS: 1, REOPENED: 1, PROVISIONALLY_CLOSED: 2, CLOSED: 3 };

/** How far the case has come: four stones on the road, the current one in yellow. For the citizen, a car drives up to it. */
export function CasePath({ status, lang, car = false }: { status: string; lang: Lang; car?: boolean }) {
  const at = STAGE[status] ?? 0;
  const road = (
    <ol className="grid grid-cols-4">
      {[0, 1, 2, 3].map((i) => {
        const state = i < at || status === "CLOSED" ? "past" : i === at ? "now" : "ahead";
        return (
          <li key={i} aria-current={i === at ? "step" : undefined} className="flex flex-col items-center text-center">
            <Stone state={state} cap={null} className="h-20 w-14 md:h-24 md:w-[4.25rem]">
              {state === "past" ? <span className="text-road"><Icon name="check" size={26} /></span> : null}
            </Stone>
            <span className={`block h-2.5 w-full ${i === 0 ? "rounded-l-full" : ""} ${i === 3 ? "rounded-r-full" : ""} ${i <= at ? "bg-road-deep" : "bg-[#c3cfc8]"}`} />
            <span className={`mt-2 px-1 text-xs leading-tight md:text-sm ${i === at ? "font-bold" : "text-soft"}`}>{t(lang, `path${i + 1}` as Key)}</span>
          </li>
        );
      })}
    </ol>
  );
  if (!car) return road;
  return <div className="road">{road}<div className="road-car" style={{ "--stage": at } as CSSProperties}><Car className="road-car-at" /></div></div>;
}

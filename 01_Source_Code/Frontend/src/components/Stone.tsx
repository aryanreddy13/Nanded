import type { ReactNode } from "react";

/** A kilometre stone. `state` says whether the case has passed it, is at it, or has yet to reach it. */
export function Stone({ cap, children, state = "past", className = "" }: {
  cap: ReactNode; children?: ReactNode; state?: "past" | "now" | "ahead"; className?: string;
}) {
  return (
    <div className={`stone ${state === "past" ? "" : `stone-${state}`} ${className}`}>
      <div className="stone-cap flex-[2]">{cap}</div>
      <div className="grid flex-[3] place-items-center px-1">{children}</div>
    </div>
  );
}

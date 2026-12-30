import { useEffect, useState } from "react";

const at = (d: Date) => d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", second: "2-digit", timeZone: "Asia/Kolkata" });

/** A running clock beside data that refreshes itself. `read`: when the data last arrived; `failed`: the last try got no answer. */
export function LiveTime({ read, failed }: { read: Date | null; failed: boolean }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold tabular-nums ${failed ? "bg-red-tint text-[#8f1c13]" : "bg-road-tint text-road"}`}>
      <span className={`size-2 rounded-full ${failed ? "bg-red-600" : "animate-pulse bg-road"}`} aria-hidden="true" />
      {failed ? `Not live${read ? `, last read at ${at(read)}` : ""}` : `Live · ${at(now)}`}
    </span>
  );
}

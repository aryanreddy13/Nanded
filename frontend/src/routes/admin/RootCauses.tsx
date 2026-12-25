import { useState } from "react";
import { api, type RootCauseRow } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { useLoad } from "../../utils/useLoad";
import { ListState, PageHead, sentence } from "./ui";

/** The server joins asset and place as "water_tank@Loha". */
const placeName = (s: string) => sentence(s.split("@")[0]) + (s.includes("@") ? `, ${s.split("@")[1]}` : "");

const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** The brief arrives with simple formatting marks: a "###" title, "- " lines and "**bold**". */
function Brief({ text }: { text: string }) {
  return (
    <div className="mt-4 max-w-[75ch] space-y-1 rounded-xl bg-ground p-4">
      {text.split("\n").filter((l) => l.trim() && !l.startsWith("#")).map((line, i) => (
        <p key={i}>{line.replace(/^- /, "").split("**").map((part, j) => (j % 2 ? <strong key={j} className="font-semibold">{part}</strong> : part))}</p>
      ))}
    </div>
  );
}

export function RootCauses() {
  const { data, failed, reload } = useLoad<RootCauseRow[]>(() => api.rootCauses());
  const [brief, setBrief] = useState<{ id: string; text: string } | null>(null);

  async function toggleBrief(id: string) {
    if (brief?.id === id) { setBrief(null); return; }
    try { setBrief({ id, text: (await api.rootCauseBrief(id)).brief }); }
    catch { setBrief({ id, text: "The brief could not be loaded. Try again." }); }
  }

  return (
    <section>
      <PageHead title={<>Root causes<RecBadge /></>} note="Places and assets that keep causing complaints. One lasting repair here can settle several cases." />
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No place or asset has repeated complaints yet.">
        <ul className="sheet px-5">
          {(data ?? []).slice(0, 6).map((r) => (
            <li key={r.id} className="border-b border-line py-4 last:border-0">
              <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
                <div>
                  <strong className="text-base font-semibold">{placeName(r.asset_or_location)}</strong>
                  <p className="text-soft">{count(r.distinct_citizens, "citizen")}, {count(r.case_ids.length, "case")}. Score {r.fcaw.score.toFixed(2)} ({r.fcaw.tier})</p>
                </div>
                <button type="button" aria-expanded={brief?.id === r.id} onClick={() => void toggleBrief(r.id)} className="btn btn-quiet btn-sm">Permanent-fix brief</button>
              </div>
              {brief?.id === r.id && <Brief text={brief.text} />}
            </li>
          ))}
        </ul>
      </ListState>
    </section>
  );
}

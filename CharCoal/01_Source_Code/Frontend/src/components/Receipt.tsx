import { useState } from "react";
import type { Lang } from "../api/client";
import { t, type Key } from "../i18n";
import { Icon } from "./Icon";
import { Mark } from "./Bridge";
import { People } from "./SameProblem";
import { Stone } from "./Stone";

function Code({ value, lang }: { value: string; lang: Lang }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(value); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* the code stays on screen to write down */ }
  }
  return (
    <div className="mt-2 flex flex-wrap items-center gap-3">
      <code className="font-mono text-base font-bold break-all">{value}</code>
      <button type="button" onClick={() => void copy()} className="btn btn-quiet btn-sm"><Icon name={copied ? "check" : "copy"} size={18} />{t(lang, copied ? "copied" : "copy")}</button>
    </div>
  );
}

/** What a citizen keeps after registering: the complaint number and, for private cases, the code. */
export function Receipt({ id, status, category, token, lang, people, note, children }: {
  id: string; people?: number | null; note?: string; status?: string; category?: string; token?: string | null; lang: Lang; children?: React.ReactNode;
}) {
  return (
    <section className="flex flex-col items-center gap-6 border-b-[10px] border-road-deep pt-4 md:flex-row md:items-end md:gap-10">
      <Stone cap={<Mark size={52} />} className="rise order-last h-60 w-52 shrink-0 md:order-none">
        <div>
          <p className="text-soft">{t(lang, "submitted")}</p>
          <strong className="mark text-[1.75rem] leading-tight font-bold whitespace-nowrap">{id}</strong>
        </div>
      </Stone>
      <div className="w-full min-w-0 pb-2 md:pb-8">
        <People n={people} lang={lang} />
        {note && <p role="status" className="mb-3 max-w-[48ch] rounded-xl bg-road-tint p-4 font-medium text-road-deep">{note}</p>}
        {status && <p className="text-[1.75rem] leading-tight font-bold">{t(lang, `st_${status}` as Key) ?? status}</p>}
        {category && <p className="mt-1 text-soft">{t(lang, "category")}: {category}</p>}
        <p className="mt-2 max-w-[42ch]">{t(lang, "keepNumber")} <a className="link" href="/track">{t(lang, "navTrack")}</a></p>
        {token && (
          <div className="mt-4 rounded-xl bg-marigold-tint p-4">
            <p className="font-semibold">{t(lang, "token")}</p>
            <Code value={token} lang={lang} />
          </div>
        )}
        {children && <div className="mt-5 flex flex-wrap gap-3">{children}</div>}
      </div>
    </section>
  );
}

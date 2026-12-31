import { useState, type ReactNode } from "react";
import type { DepartmentQuestion, Lang } from "../api/client";
import { t } from "../i18n";

/** Questions of the supervisor or the department to the citizen. The page is public, so an answer is never shown here again. */
export function AskedByDepartment({ items, lang, busy, onSend, children }: {
  items: DepartmentQuestion[]; lang: Lang; busy: boolean; onSend: (question: number, answer: string) => void; children?: ReactNode;
}) {
  const [text, setText] = useState("");
  const open = items.find((q) => !q.answered);  // one after the other
  if (!open) return null;
  return (
    <form className="sheet mt-10 max-w-2xl space-y-4 p-5 md:p-7" onSubmit={(e) => { e.preventDefault(); onSend(open.id, text.trim()); }}>
      <h2 className="text-[1.5rem] leading-tight font-bold">{t(lang, "askedTitle")}</h2>
      <p>{open.question}</p>
      <label className="block font-medium">{t(lang, "askedAnswer")}
        <textarea className="field mt-1" rows={3} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      {children}
      <button type="submit" className="btn btn-primary" disabled={busy || text.trim().length < 2}>{t(lang, "askedSend")}</button>
    </form>
  );
}

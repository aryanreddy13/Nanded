import { useState, type FormEvent } from "react";
import type { Answers, Lang, Question } from "../api/client";
import { t } from "../i18n";

/** The questions the policy in force asks about this complaint. The server names them; nothing about them is known here. */
export function QuestionForm({ questions, lang, busy, onSave, children, title, note, save: saveLabel }: {
  questions: Question[]; lang: Lang; busy: boolean; onSave: (answers: Answers) => void; children?: React.ReactNode;
  title?: string; note?: string; save?: string;
}) {
  const [given, setGiven] = useState<Record<string, string | boolean>>({});
  const set = (id: string, v: string | boolean) => setGiven((g) => ({ ...g, [id]: v }));
  const valid = (q: Question) => {
    const v = given[q.id];
    if (q.type !== "integer") return typeof v === "boolean" || Boolean(v?.trim());
    return typeof v === "string" && /^\d+$/.test(v.trim()) && Number(v) >= (q.low ?? 0) && Number(v) <= (q.high ?? Infinity);
  };

  function save(e: FormEvent) {
    e.preventDefault();
    onSave(Object.fromEntries(questions.map((q) => [q.id, q.type === "integer" ? Number(given[q.id]) : typeof given[q.id] === "string" ? (given[q.id] as string).trim() : given[q.id]])));
  }

  return (
    <form onSubmit={save} className="space-y-5">
      <div>
        <h3 className="text-[1.125rem] leading-tight font-bold">{title ?? t(lang, "moreNeeded")}</h3>
        <p className="mt-1 text-soft">{note ?? t(lang, "moreNeededNote")}</p>
      </div>
      {questions.map((q) => {
        const choices = q.type === "boolean" ? [{ value: true, label: t(lang, "answerYes") }, { value: false, label: t(lang, "answerNo") }]
          : q.options.map((o) => ({ value: o.value, label: o.label[lang] }));
        if (q.type === "boolean" || q.type === "enum") {
          return (
            <fieldset key={q.id}>
              <legend className="font-medium">{q.prompt[lang]}</legend>
              <div className="mt-2 flex flex-wrap gap-2">
                {choices.map((c) => (
                  <label key={String(c.value)} className="btn btn-quiet btn-sm cursor-pointer has-checked:bg-road has-checked:text-white has-focus-visible:outline-2 has-focus-visible:outline-offset-2">
                    <input type="radio" className="sr-only" name={q.id} checked={given[q.id] === c.value} onChange={() => set(q.id, c.value)} />{c.label}
                  </label>
                ))}
              </div>
            </fieldset>
          );
        }
        return (
          <label key={q.id} className="block font-medium">{q.prompt[lang]}{q.type === "integer" && <span className="font-normal text-soft"> ({q.low}–{q.high})</span>}
            <input className="field mt-1" value={(given[q.id] as string) ?? ""} maxLength={q.type === "integer" ? 9 : 300} inputMode={q.type === "integer" ? "numeric" : undefined}
              onChange={(e) => set(q.id, e.target.value)} />
          </label>
        );
      })}
      {children}
      <button type="submit" className="btn btn-act" disabled={busy || !questions.every(valid)}>{saveLabel ?? t(lang, "saveAnswers")}</button>
    </form>
  );
}

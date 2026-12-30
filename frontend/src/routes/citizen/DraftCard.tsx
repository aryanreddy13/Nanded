import { useEffect, useState } from "react";
import type { Answers, Draft, Lang } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { Choices } from "../../components/Choices";
import { Icon } from "../../components/Icon";
import { QuestionForm } from "../../components/QuestionForm";
import { t, type Key } from "../../i18n";

interface Props {
  draft: Draft;
  lang: Lang;
  onConfirm: () => void;
  onPickTaluka?: (taluka: string, label: string) => void;
  onPickCategory?: (categoryId: string, label: string) => void;
  onWrongCategory?: () => void;
  onSubmitUnverified?: () => void;
  /** The citizen's lines in the language being shown, when they were said in another. */
  words?: Record<string, string>;
  onUseLocation?: () => void;
  /** The citizen may keep their details from the officers. */
  anonymous?: boolean; onAnonymous?: (on: boolean) => void;
  onAnswers?: (answers: Answers) => void;
  /** Whether the server keeps the draft for a while; null before anybody knows. */
  kept?: boolean | null;
  busy: boolean;
  children?: React.ReactNode;
}

const Row = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="border-t border-line py-3">
    <dt className="text-xs text-soft">{label}</dt>
    <dd className="font-medium">{children}</dd>
  </div>
);

export function DraftCard({ draft, lang, onConfirm, onPickTaluka, onPickCategory, onWrongCategory, onSubmitUnverified, words = {}, onUseLocation, onAnswers, kept = null, anonymous = false, onAnonymous, busy, children }: Props) {
  const cat = draft.category_suggestion;
  const place = draft.place_text || [draft.location.locality, draft.location.taluka].filter(Boolean).join(", ");
  const [changing, setChanging] = useState(false);
  useEffect(() => setChanging(false), [place]);
  const askPlace = !draft.place_from_device || changing;
  const places = askPlace ? draft.taluka_options : [];

  const questions = draft.questions ?? [];
  const missing = draft.missing_details.filter((m) => !questions.some((q) => q.id === m));

  // In an emergency nothing is asked: it can be sent without a place.
  const ready = draft.ready_to_confirm || Boolean(draft.help && draft.allow_unverified_location);

  return (
    <div className="sheet p-5 md:p-6">
      <h3 className="text-[1.375rem] leading-tight font-bold">{t(lang, "draft")}</h3>
      {kept !== null && <p role="status" className="text-xs text-soft">{t(lang, kept ? "draft_saved" : "draft_waiting")}</p>}
      {draft.shield && <p className="mt-3 flex gap-2.5 rounded-xl bg-road-tint p-3 font-medium text-road-deep"><Icon name="shield" /><span>{t(lang, "shield")}</span></p>}
      <p className="my-4 whitespace-pre-wrap">{draft.description.split("\n").map((l) => words[l] ?? l).join("\n")}</p>
      <dl>
        {cat && <Row label={t(lang, "category")}>{cat.label}<RecBadge text={t(lang, "recommendation")} />
          {onWrongCategory && <button type="button" disabled={busy} onClick={onWrongCategory} className="link mt-1 block text-left">{t(lang, "wrongCategory")}</button>}</Row>}
        {place && <Row label={t(lang, "place")}>{place}
          {draft.place_from_device && <span className="block text-xs font-normal text-soft">{t(lang, "fromLocation")}</span>}
          {draft.place_from_device && !changing && <button type="button" disabled={busy} onClick={() => setChanging(true)} className="link mt-1 block text-left">{t(lang, "wrongCategory")}</button>}</Row>}
        {missing.length > 0 && (
          <Row label={t(lang, "missing")}>{missing.map((m) => t(lang, `missing_${m}` as Key) || m).join(", ")}</Row>
        )}
      </dl>

      {(draft.category_options?.length || places?.length) ? (
        <div className="space-y-4 border-t border-line py-4">
          {onUseLocation && draft.missing_details.includes("taluka") && (
            <button type="button" disabled={busy} onClick={onUseLocation} className="btn btn-act w-full"><Icon name="pin" />{t(lang, "useLocation")}</button>
          )}
          <Choices lang={lang} busy={busy} places={places} categories={draft.category_options}
            onPlace={(id, label) => onPickTaluka?.(id, label)} onCategory={(id, label) => onPickCategory?.(id, label)}
            onNotListed={draft.allow_unverified_location ? onSubmitUnverified : undefined} />
        </div>
      ) : null}

      {questions.length > 0 && missing.length === 0 && onAnswers && (
        <div className="border-t border-line py-4"><QuestionForm key={questions.map((q) => q.id).join()} questions={questions} lang={lang} busy={busy} onSave={onAnswers} /></div>
      )}
      {children && <div className="border-t border-line py-4">{children}</div>}
      {onAnonymous && (
        <div className="flex items-start justify-between gap-4 border-t border-line py-4">
          <div><p id="anon" className="font-semibold">{t(lang, "anonymous")}</p><p id="anon-note" className="mt-1 text-sm text-soft">{t(lang, "anonymousNote")}</p></div>
          <button type="button" role="switch" aria-checked={anonymous} aria-labelledby="anon" aria-describedby="anon-note" disabled={busy} onClick={() => onAnonymous(!anonymous)}
            className={`relative mt-0.5 h-8 w-14 shrink-0 rounded-full transition-colors ${anonymous ? "bg-road" : "bg-[#9aaaa2]"}`}>
            <span aria-hidden="true" className={`absolute top-1 left-1 size-6 rounded-full bg-white transition-transform ${anonymous ? "translate-x-6" : ""}`} />
          </button>
        </div>
      )}
      <button type="button" className="btn btn-primary w-full" disabled={!ready || busy} onClick={draft.ready_to_confirm ? onConfirm : onSubmitUnverified}>
        {t(lang, "confirm")}
      </button>
    </div>
  );
}

import { View } from "react-native";
import type { Deadlines } from "../lib/api";
import { named, t, type Lang } from "../lib/i18n";
import { color } from "../lib/theme";
import { Card, T } from "./ui";

const MONTHS: Record<Lang, string[]> = {
  en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
  hi: ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
  mr: ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर"],
};
/** Written out here because phones differ in which languages they can format dates in. */
// Dates are Indian calendar days, wherever the phone is: shifted by 5:30 and then read as UTC.
export const day = (iso: string, lang: Lang) => { const d = new Date(new Date(iso).getTime() + 330 * 60_000); return `${d.getUTCDate()} ${MONTHS[lang][d.getUTCMonth()]} ${d.getUTCFullYear()}`; };

/** The original deadline of a reopened case and, apart from it, one for every rework; as on the website. */
export function DeadlineList({ data, lang }: { data: Deadlines; lang: Lang }) {
  const rows = [
    { key: "original", name: t(lang, "originalDeadline"), start: t(lang, "submittedOn"), ...data.original },
    ...data.rework.map((r) => ({ key: `rework-${r.round}`, name: `${t(lang, "reworkDeadline")}${data.rework.length > 1 ? ` ${r.round}` : ""}`, start: t(lang, "reopenedOn"), ...r })),
  ];
  return (
    <Card>
      <T weight="bold">{t(lang, "deadlines")}</T>
      {rows.map((r) => (
        <View key={r.key}>
          <T weight="semibold">{r.name}: {day(r.due_at, lang)}</T>
          <T tone={color.soft}>{r.start}: {day(r.from, lang)}</T>
          <T weight="semibold" tone={r.status === "missed" ? color.red : undefined}>{named(lang, `dl_${r.status}`, r.status)}</T>
        </View>
      ))}
    </Card>
  );
}

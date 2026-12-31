import { View } from "react-native";
import type { PolicyChange } from "../lib/api";
import { t, type Lang } from "../lib/i18n";
import { color } from "../lib/theme";
import { day } from "./Deadlines";
import { Card, T } from "./ui";

/** What each change of the rules did to this complaint: who has it, by when, and what is asked; as on the website. */
export function PolicyChanges({ changes, lang }: { changes: PolicyChange[]; lang: Lang }) {
  const line = (name: string, from: string | undefined, to: string | undefined) => (
    <View>
      <T size={14} tone={color.soft}>{name}</T>
      <T weight="semibold">{to}</T>
      {!!from && from !== to && <T tone={color.soft}>{t(lang, "ruleWas")}: {from}</T>}
    </View>
  );
  return (
    <Card>
      <T weight="bold">{t(lang, "rulesChanged")}</T>
      <T>{t(lang, "rulesChangedNote")}</T>
      {[...changes].reverse().map((c) => (
        <View key={c.version} style={{ borderTopWidth: 1, borderColor: color.line, paddingTop: 10, gap: 8 }}>
          <T weight="semibold">V{c.version}, {day(c.at, lang)}</T>
          {line(t(lang, "ruleDept"), c.department[0]?.[lang], c.department[1]?.[lang])}
          {line(t(lang, "ruleDue"), day(c.due_at[0], lang), day(c.due_at[1], lang))}
          {c.asks.length > 0 && line(t(lang, "ruleAsk"), undefined, c.asks.map((q) => q.prompt[lang]).join(", "))}
        </View>
      ))}
    </Card>
  );
}

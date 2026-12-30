import { StyleSheet, View } from "react-native";
import type { DepartmentProgress as Item } from "../lib/api";
import { named, t, type Lang } from "../lib/i18n";
import { color } from "../lib/theme";
import { SolarSystemMobile } from "./SolarSystemMobile";
import { Card, T } from "./ui";

/** The same solar system view as on the website, worked out by the same file. The list below says it all in words. */
export function DepartmentProgress({ items, caseId, lang, day }: { items: Item[]; caseId: string; lang: Lang; day: (iso: string, lang: Lang) => string }) {
  const done = items.filter((i) => i.status === "COMPLETED").length;
  const state = (i: Item) => named(lang, `task_${i.status}`, i.status);
  return (
    <Card>
      <T weight="bold" size={22}>{t(lang, "deptWork")}</T>
      <T tone={color.soft}>{t(lang, "deptWorkNote")} {done}/{items.length} {t(lang, "deptDone")}</T>
      <SolarSystemMobile caseId={caseId} label={items.map((i) => `${i.number} ${i.department_name[lang]}: ${state(i)}`).join(". ")} items={items} />
      {items.map((i) => (
        <View key={i.number} style={s.row}>
          <T weight="semibold">{i.number}. {i.department_name[lang]}{i.primary ? ` (${t(lang, "mainDept")})` : ""}</T>
          <T weight="semibold" tone={i.status === "ESCALATED" ? color.red : color.road}>{state(i)}{i.completed_at ? `, ${day(i.completed_at, lang)}` : ""}</T>
          {i.waiting_for.length > 0 && <T tone={color.soft}>{t(lang, "waitsFor")}: {i.waiting_for.map((w) => w[lang]).join(", ")}</T>}
        </View>
      ))}
    </Card>
  );
}

const s = StyleSheet.create({
  row: { borderTopWidth: 1, borderColor: color.line, paddingTop: 10 },
});

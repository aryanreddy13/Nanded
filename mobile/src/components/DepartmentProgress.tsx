import { StyleSheet, View } from "react-native";
import type { DepartmentProgress as Item } from "../lib/api";
import { named, t, type Lang } from "../lib/i18n";
import { color } from "../lib/theme";
import { Card, T } from "./ui";

/** Which departments work on the case and how far each one is, in words, as on the website. */
export function DepartmentProgress({ items, lang, day }: { items: Item[]; lang: Lang; day: (iso: string, lang: Lang) => string }) {
  const done = items.filter((i) => i.status === "COMPLETED").length;
  const state = (i: Item) => named(lang, `task_${i.status}`, i.status);
  return (
    <Card>
      <T weight="bold" size={22}>{t(lang, "deptWork")}</T>
      <T tone={color.soft}>{t(lang, "deptWorkNote")} {done}/{items.length} {t(lang, "deptDone")}</T>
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

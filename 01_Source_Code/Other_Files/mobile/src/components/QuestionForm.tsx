import { useState, type ReactNode } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import type { Answers, Question } from "../lib/api";
import { t } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { Button, Field, T } from "./ui";

/** The questions the policy in force asks about this complaint. The server names them; nothing about them is known here. */
export function QuestionForm({ questions, busy, onSave, children, title, note, save }: {
  questions: Question[]; busy: boolean; onSave: (answers: Answers) => void; children?: ReactNode; title?: string; note?: string; save?: string;
}) {
  const [lang] = useLang();
  const [given, setGiven] = useState<Record<string, string | boolean>>({});
  const set = (id: string, v: string | boolean) => setGiven((g) => ({ ...g, [id]: v }));
  const valid = (q: Question) => {
    const v = given[q.id];
    if (q.type !== "integer") return typeof v === "boolean" || Boolean(v?.trim());
    return typeof v === "string" && /^\d+$/.test(v.trim()) && Number(v) >= (q.low ?? 0) && Number(v) <= (q.high ?? Infinity);
  };
  const answer = (q: Question) => { const v = given[q.id]; return q.type === "integer" ? Number(v) : typeof v === "string" ? v.trim() : v; };

  return (
    <View style={{ gap: 16 }}>
      <View style={{ gap: 4 }}>
        <T weight="bold" size={20}>{title ?? t(lang, "moreNeeded")}</T>
        <T tone={color.soft}>{note ?? t(lang, "moreNeededNote")}</T>
      </View>
      {questions.map((q) => {
        if (q.type === "text" || q.type === "integer") {
          return <Field key={q.id} label={q.type === "integer" ? `${q.prompt[lang]} (${q.low}–${q.high})` : q.prompt[lang]} value={(given[q.id] as string) ?? ""} onChangeText={(v) => set(q.id, v)}
            keyboardType={q.type === "integer" ? "number-pad" : "default"} maxLength={q.type === "integer" ? 9 : 300} />;
        }
        const choices = q.type === "boolean" ? [{ value: true, label: t(lang, "answerYes") }, { value: false, label: t(lang, "answerNo") }] : q.options.map((o) => ({ value: o.value, label: o.label[lang] }));
        return (
          <View key={q.id} accessibilityRole="radiogroup" accessibilityLabel={q.prompt[lang]} style={{ gap: 8 }}>
            <T weight="semibold">{q.prompt[lang]}</T>
            <View style={s.choices}>
              {choices.map((c) => {
                const on = given[q.id] === c.value;
                return (
                  <Pressable key={String(c.value)} accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={c.label} onPress={() => set(q.id, c.value)} style={[s.choice, on && s.on]}>
                    <T weight="semibold" tone={on ? color.white : color.ink}>{c.label}</T>
                  </Pressable>
                );
              })}
            </View>
          </View>
        );
      })}
      {children}
      <Button kind="act" label={save ?? t(lang, "saveAnswers")} disabled={busy || !questions.every(valid)} onPress={() => onSave(Object.fromEntries(questions.map((q) => [q.id, answer(q)])))} />
    </View>
  );
}

const s = StyleSheet.create({
  choices: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  choice: { minHeight: 48, borderRadius: 12, borderWidth: 1, borderColor: "#b9c5be", paddingHorizontal: 16, justifyContent: "center", backgroundColor: color.white },
  on: { backgroundColor: color.road, borderColor: color.road },
});

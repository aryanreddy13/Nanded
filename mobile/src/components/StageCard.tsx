import { View } from "react-native";
import type { Stage } from "../lib/api";
import { named, t, type Lang } from "../lib/i18n";
import { color } from "../lib/theme";
import { day } from "./Deadlines";
import { Card, T } from "./ui";

/** Which level has the complaint now, by when an answer is expected and what happened to get there; as on the website. */
export function StageCard({ stage, lang }: { stage: Stage; lang: Lang }) {
  return (
    <Card>
      <T size={14} tone={color.soft}>{t(lang, "stage")}</T>
      <T weight="bold" tone={stage.level === "authority" ? color.red : undefined}>{named(lang, `stage_${stage.level}`, stage.level)}</T>
      {!!stage.expected_by && <T>{t(lang, "stageBy")}: <T weight="semibold">{day(stage.expected_by, lang)}</T></T>}
      {stage.times.map((x, i) => <View key={i}><T>{named(lang, `stageDid_${x.what}`, x.what)}</T><T tone={color.soft}>{day(x.at, lang)}</T></View>)}
    </Card>
  );
}

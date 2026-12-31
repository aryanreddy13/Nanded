import Ionicons from "@expo/vector-icons/Ionicons";
import { useState } from "react";
import { Linking, View } from "react-native";
import type { SameChoice, SameMatch, UrgentReason } from "../../../frontend/src/api/types";
import { t, type Key, type Lang } from "../lib/i18n";
import { color } from "../lib/theme";
import { Button, Card, T } from "./ui";

export const peopleText = (n: number, lang: Lang) => (n === 1 ? t(lang, "peopleOne") : t(lang, "peopleMany").replace("{n}", String(n)));

/** How many different citizens reported this. Nothing for a confidential case, whose count is never sent. */
export function People({ n, lang }: { n?: number | null; lang: Lang }) {
  if (!n) return null;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 7 }}>
      <Ionicons name="people" size={20} color={color.roadDeep} />
      <T weight="semibold" tone={color.roadDeep} style={{ flexShrink: 1 }}>{peopleText(n, lang)}</T>
    </View>
  );
}

/** The numbers to call. Help never waits for the portal. */
export function CallNow({ lang }: { lang: Lang }) {
  return (
    <View accessibilityRole="alert" style={{ backgroundColor: color.red, borderRadius: 18, padding: 18, gap: 12 }}>
      <T weight="semibold" tone={color.white}>{t(lang, "smCall")}</T>
      {(["112", "108"] as const).map((n) => <Button key={n} kind="danger" icon="call" label={t(lang, `call${n}`)} style={{ minHeight: 58, justifyContent: "flex-start" }} onPress={() => { Linking.openURL(`tel:${n}`).catch(() => {}); }} />)}
    </View>
  );
}

const REASONS: [UrgentReason, Key][] = [["danger", "smDanger"], ["worse", "smWorse"], ["near_site", "smNear"], ["other", "smOther"]];
export function UrgentReasons({ lang, busy, onPick }: { lang: Lang; busy: boolean; onPick: (r: UrgentReason) => void }) {
  return (
    <View style={{ gap: 8 }}>
      <T weight="semibold">{t(lang, "smWhy")}</T>
      {REASONS.map(([r, key]) => <Button key={r} kind="quiet" label={t(lang, key)} disabled={busy} style={{ justifyContent: "flex-start" }} onPress={() => onPick(r)} />)}
    </View>
  );
}

const LABEL: Record<SameChoice, Key> = { details: "smDetails", urgent: "smUrgent", same: "smJoin", help: "smHelp", different: "smDifferent" };

/** The text is also read out on the phone, so it begins with what the card already has as its title. */
const withoutTitle = (m: SameMatch) => m.text.replace(!m.sure ? /^[^?]*\?\s*/ : m.kind === "mine" ? /^[^:]*:\s*/ : /^$/, "");

/** A case that may be about the same problem, and what the citizen can do about it. */
export function SameCard({ match, lang, busy, onPick }: { match: SameMatch; lang: Lang; busy: boolean; onPick: (c: SameChoice, reason?: UrgentReason) => void }) {
  const [asks, setAsks] = useState(false);
  return (
    <Card>
      <People n={match.people} lang={lang} />
      <T accessibilityRole="header" weight="bold" size={22}>{t(lang, !match.sure ? "smMineAsk" : match.kind === "mine" ? "smMine" : "smArea")}</T>
      {!!match.area_title && <T weight="semibold">{match.area_title}</T>}
      <T>{withoutTitle(match)}</T>
      {match.choices.map((c, i) => (
        <View key={c} style={{ gap: 6 }}>
          <Button kind={i === 0 ? "primary" : c === "help" ? "danger" : "quiet"} label={t(lang, LABEL[c])} disabled={busy} onPress={() => (c === "urgent" ? setAsks(!asks) : onPick(c))} />
          {c === "help" && <T size={14} tone={color.soft}>{t(lang, "smHelpNote")}</T>}
          {c === "urgent" && asks && <UrgentReasons lang={lang} busy={busy} onPick={(r) => onPick("urgent", r)} />}
        </View>
      ))}
    </Card>
  );
}

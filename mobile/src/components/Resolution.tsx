import { useEffect, useState } from "react";
import { Image, View } from "react-native";
import type { VerificationView } from "../../../frontend/src/api/types";
import { BASE, api, type Proof } from "../lib/api";
import { t, type Lang } from "../lib/i18n";
import { color } from "../lib/theme";
import { day } from "./Deadlines";
import { Button, Card, T } from "./ui";

const Photo = ({ url, name }: { url: string; name: string }) => (
  <View style={{ gap: 4 }}>
    <Image accessible accessibilityRole="image" accessibilityLabel={name} source={{ uri: BASE + url }} resizeMode="contain" style={{ width: "100%", height: 240, borderRadius: 12, backgroundColor: color.roadTint }} />
    <T size={15} tone={color.soft}>{name}</T>
  </View>
);

/** What the department reported as done, next to the complaint, so that the citizen can judge it before answering. As on the website. */
export function Resolution({ id, lang, mine, proof, ask, run }: {
  id: string; lang: Lang; /** The login already proves whose case it is. */ mine: boolean; proof: () => Proof;
  /** Asks for the private code first. */ ask: (action: () => void) => () => void; /** Shows what went wrong. */ run: (action: () => Promise<void>) => Promise<void>;
}) {
  const [data, setData] = useState<VerificationView | null>(null);
  useEffect(() => {
    if (!mine) return;
    let live = true;
    api.resolution(id, {}).then((d) => { if (live) setData(d); }, () => {});
    return () => { live = false; };
  }, [id, mine]);
  if (!data) return <Button kind="quiet" icon="image-outline" label={t(lang, "resShow")} onPress={ask(() => void run(async () => setData(await api.resolution(id, proof()))))} />;
  const last = data.cycles.find((c) => c.report);
  if (!last?.report) return null;
  const photos = last.evidence.filter((e) => e.url);
  return (
    <Card>
      <T weight="bold" size={22}>{t(lang, "resTitle")}</T>
      <T>{last.report.action_text}</T>
      <T tone={color.soft}>{t(lang, "resOn")}: {day(last.report.created_at, lang)}</T>
      {!!data.complaint?.description && <T><T weight="semibold">{t(lang, "resComplaint")}: </T>{data.complaint.description}</T>}
      {data.complaint?.photos.map((u) => <Photo key={u} url={u} name={t(lang, "resYourPhoto")} />)}
      {photos.map((e) => <Photo key={e.id} url={e.url!} name={t(lang, e.stage === "before" ? "resBefore" : "resAfter")} />)}
      {data.complaint?.description === null && !photos.length && <T tone={color.soft}>{t(lang, "resNoPhotos")}</T>}
      {last.citizen_answer?.answer === "REJECTED" && <T weight="semibold">{t(lang, "resRejected")}: {last.citizen_answer.reason}</T>}
    </Card>
  );
}

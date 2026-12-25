import { useState } from "react";
import { ScrollView, View } from "react-native";
import { Road } from "../components/Road";
import { Button, Card, Field, Notice, T, Top } from "../components/ui";
import { ApiError, api, type Grievance } from "../lib/api";
import { named, t, type Key, type Lang } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";

const ERRORS: Record<number, Key> = { 403: "errProof", 404: "errNotFound", 409: "errState" };
const MONTHS: Record<Lang, string[]> = {
  en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
  hi: ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
  mr: ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर"],
};
/** Written out here because phones differ in which languages they can format dates in. */
const day = (iso: string, lang: Lang) => { const d = new Date(iso); return `${d.getDate()} ${MONTHS[lang][d.getMonth()]} ${d.getFullYear()}`; };

export default function Track() {
  const [lang] = useLang();
  const [id, setId] = useState("");
  const [proof, setProof] = useState("");
  const [reason, setReason] = useState("");
  const [g, setG] = useState<Grievance | null>(null);
  const [msg, setMsg] = useState<{ key: Key; status: string } | null>(null);
  const [error, setError] = useState<Key | null>(null);
  const [busy, setBusy] = useState(false);
  const status = (v: string) => named(lang, `st_${v}`, v);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(null); setMsg(null);
    try { await action(); } catch (e) { setError(e instanceof ApiError ? ERRORS[e.status] ?? "errGeneric" : "errNetwork"); } finally { setBusy(false); }
  }
  const find = () => run(async () => { setG(null); setProof(""); setG(await api.grievance(id.trim().toUpperCase())); });

  const decide = (fixed: boolean) => run(async () => {
    if (!g) return;
    // Confidential cases store no phone number: the private code is the only proof of who the citizen is.
    const p = g.sensitive ? { case_token: proof.trim() || undefined } : { phone: proof.trim() || undefined };
    const r = fixed ? await api.confirmFixed(g.grievance_id, p) : await api.notFixed(g.grievance_id, { ...p, reason: reason.trim() || "Issue not resolved" });
    setG(await api.grievance(g.grievance_id));
    setMsg({ key: fixed ? "confirmed" : "disputed", status: r.status });
  });

  return (
    <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ paddingBottom: 40 }}>
      <Top title={t(lang, "track")}>
        <View style={{ gap: 12, marginTop: 16 }}>
          <Field label={t(lang, "trackId")} value={id} onChangeText={setId} placeholder="NS-000001" autoCapitalize="characters" autoCorrect={false} returnKeyType="search" onSubmitEditing={() => { if (id.trim()) void find(); }} />
          <Button label={t(lang, "trackBtn")} disabled={busy || !id.trim()} onPress={() => void find()} />
          <T>{t(lang, "trackHint")}</T>
        </View>
      </Top>
      <View style={{ padding: 20, gap: 22 }}>
        {error && <Notice text={t(lang, error)} />}
        {g && (
          <>
            <View>
              <T weight="bold" size={30} selectable>{g.grievance_id}</T>
              <T weight="semibold">{status(g.status)}, {t(lang, "due")} {day(g.due_at, lang)}</T>
            </View>
            <Road status={g.status} />
            {msg && <Notice kind="info" text={`${t(lang, msg.key)}: ${status(msg.status)}`} />}
            {g.status === "PROVISIONALLY_CLOSED" && (
              <Card>
                <T weight="bold" size={22}>{t(lang, "isFixed")}</T>
                <Field label={t(lang, g.sensitive ? "caseCode" : "trackPhone")} value={proof} onChangeText={setProof} keyboardType={g.sensitive ? "default" : "phone-pad"} autoCapitalize="none" autoCorrect={false} />
                <Field label={t(lang, "disputeReason")} value={reason} onChangeText={setReason} />
                <Button label={t(lang, "confirmFix")} disabled={busy} onPress={() => void decide(true)} />
                <Button kind="danger" label={t(lang, "disputeFix")} disabled={busy} onPress={() => void decide(false)} />
              </Card>
            )}
            {g.history.length > 0 && (
              <View style={{ borderTopWidth: 1, borderColor: color.line, paddingTop: 16, gap: 12 }}>
                <T weight="bold">{t(lang, "history")}</T>
                {g.history.map((h, i) => (
                  <View key={i}>
                    {/* As on the website: automatic steps show only their result, and notes exist only in English. */}
                    <T><T weight="semibold">{status(h.to)}</T>{h.actor !== "AI_SYSTEM" && <T tone={color.soft}> ({named(lang, `actor_${h.actor}`, h.actor)})</T>}</T>
                    {lang === "en" && h.actor !== "AI_SYSTEM" && !!h.note && <T tone={color.soft}>{h.note}</T>}
                  </View>
                ))}
              </View>
            )}
          </>
        )}
      </View>
    </ScrollView>
  );
}

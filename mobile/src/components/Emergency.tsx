import { useEffect, useRef, useState } from "react";
import { Linking, View } from "react-native";
import { api, type Help, type Spot } from "../lib/api";
import { t, type Key } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { whereAmI } from "../lib/where";
import { Button, Field, T } from "./ui";

interface Props { sessionId: string; draftId: string; help?: Help | null; phone?: string; spot?: Spot | null; onHelp: (h: Help) => void }

/** Help first: numbers to call, what the alert reached, and the location sent on its own. Nothing here has to be filled in
 *  or asked for: the alert went out by itself, and only one that failed can be tried again. */
export function Emergency({ sessionId, draftId, help, phone = "", spot = null, onHelp }: Props) {
  const [lang] = useLang();
  const [step, setStep] = useState<"idle" | "locating" | "noLocation" | "sending" | "added">("idle");
  const [name, setName] = useState("");
  const [number, setNumber] = useState(phone);
  const [bad, setBad] = useState<Key | null>(null);
  const began = useRef(false);

  async function send(more: Partial<Spot> & { name?: string; phone?: string }, after: typeof step = "idle") {
    setBad(null);
    try {
      const h = await api.emergency({ session_id: sessionId, draft_id: draftId, language: lang, ...more });
      onHelp({ ...h, has_location: h.has_location || Boolean(help?.has_location) });
      setStep(after);
    } catch { setStep("idle"); setBad(more.phone ? "errPhone" : "alertFailed"); }
  }

  async function locate(first: boolean) {
    setStep("locating");
    const at = spot ?? await whereAmI();
    const caller = phone.trim() ? { phone: phone.trim() } : {};
    if (at || (first && (caller.phone || help?.state !== "sent"))) await send({ ...at, ...caller }, at ? "idle" : "noLocation");
    else setStep("noLocation");
  }

  useEffect(() => {
    if (began.current || !help || help.state === "off" || help.has_location) return;
    began.current = true;
    void locate(true);
  }, [help]);

  const sent = help?.state === "sent";
  const busy = step === "locating" || step === "sending";
  const lines = [
    sent && `${t(lang, "alertSent")}: ${help.sent_to.map((x) => t(lang, `svc_${x}` as Key)).join(", ")}`,
    (bad || (help && !sent)) && t(lang, bad ?? (help?.state === "off" || help?.state === "failed" ? "sosNotSent" : "alertFailed")),
    step === "locating" && t(lang, "locating"),
    sent && help.has_location && t(lang, "located"),
    step === "noLocation" && !help?.has_location && t(lang, "noLocation"),
    step === "added" && t(lang, "detailsSent"),
  ].filter((x): x is string => Boolean(x));
  return (
    <View style={{ backgroundColor: color.red, borderRadius: 18, padding: 18, gap: 12 }}>
      <T accessibilityRole="header" weight="bold" size={26} tone={color.white}>{t(lang, "emergencyTitle")}</T>
      {([["108", "call108"], ["112", "call112"]] as const).map(([n, k]) => (
        <Button key={n} kind="danger" icon="call" label={t(lang, k)} style={{ minHeight: 64, justifyContent: "flex-start" }} onPress={() => { Linking.openURL(`tel:${n}`).catch(() => {}); }} />
      ))}
      <View accessibilityRole="alert" accessibilityLiveRegion="assertive" style={{ gap: 4 }}>
        {lines.map((l) => <T key={l} weight="semibold" tone={color.white}>{l}</T>)}
      </View>
      {help?.state === "failed" && <Button kind="danger" label={t(lang, "alertSend")} disabled={busy} onPress={() => void locate(true)} />}
      {sent && !help.has_location && !busy && <Button kind="danger" icon="location-outline" label={t(lang, "sendLocation")} onPress={() => void locate(false)} />}
      {sent && step !== "added" && (
        <View style={{ backgroundColor: color.white, borderRadius: 12, padding: 14, gap: 12 }}>
          <Field label={t(lang, "yourName")} value={name} onChangeText={setName} autoComplete="name" maxLength={80} />
          <Field label={t(lang, "phone")} value={number} onChangeText={setNumber} keyboardType="phone-pad" autoComplete="tel" maxLength={20} />
          <Button kind="quiet" label={t(lang, "sendDetails")} disabled={busy || !(name.trim() || number.trim())}
            onPress={() => { setStep("sending"); void send({ name: name.trim(), phone: number.trim() }, "added"); }} />
        </View>
      )}
    </View>
  );
}

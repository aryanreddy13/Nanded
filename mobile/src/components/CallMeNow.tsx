import Ionicons from "@expo/vector-icons/Ionicons";
import { useCallback, useEffect, useState } from "react";
import { AppState, Linking, Pressable, View } from "react-native";
import { HELPLINE, HELPLINE_SHOWN, callbackError, callbackView, clock, mobileNumber, type CallbackInfo, type CallbackView } from "../../../frontend/src/utils/callback";
import { ApiError, api } from "../lib/api";
import { citizen } from "../lib/citizen";
import { t } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { Button, Card, Field, Notice, T, type IconName } from "./ui";

const LOOK_MS = 20_000;

export const Way = ({ icon, title, note }: { icon: IconName; title: string; note?: string }) => (
  <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
    <Ionicons name={icon} size={24} color={color.road} />
    <View style={{ flex: 1 }}>
      <T accessibilityRole="header" weight="bold" size={20}>{title}</T>
      {note && <T size={15} weight="semibold" tone={color.road}>{note}</T>}
    </View>
  </View>
);

/** Sarvam rings the citizen's own phone: no microphone, no browser. What is shown about the call comes from the server,
 *  which has it from Sarvam. */
export function CallMeNow() {
  const [lang] = useLang();
  const [phone, setPhone] = useState(() => citizen.get()?.phone ?? "");
  const [consent, setConsent] = useState(false);
  const [asking, setAsking] = useState(false);
  const [view, setView] = useState<CallbackView | null>(null);
  const [now, setNow] = useState(Date.now());
  const [off, setOff] = useState(false);
  const demo = citizen.get()?.phone === ""; // the demo login proved no number

  const look = useCallback(async () => {
    const mine = await api.callbackMine().catch(() => null);
    const next = mine && (mine.retry_after_s ?? 0) > 0 ? callbackView(mine) : null;
    if (next) setView(next);
  }, []);
  useEffect(() => {
    api.callbackInfo().then((i) => setOff(!i.enabled), () => {});
    void look();
    const back = AppState.addEventListener("change", (s) => { if (s === "active") { setNow(Date.now()); void look(); } }); // after the call
    return () => back.remove();
  }, [look]);
  const waiting = view ? view.until > now : false;
  useEffect(() => {
    if (!waiting) return;
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, [waiting]);
  const open = Boolean(view?.open) && waiting;
  useEffect(() => {
    if (!open) return;
    const again = setInterval(() => { if (AppState.currentState !== "background") void look(); }, LOOK_MS);
    return () => clearInterval(again);
  }, [open, look]);

  async function ask() {
    if (asking) return;
    setAsking(true); setView(null);
    try { setView(callbackView(await api.callbackRequest(phone, true))); }
    catch (e) { setView(e instanceof ApiError ? callbackError(e.status, e.detail) : callbackError(null, null)); }
    finally { setNow(Date.now()); setAsking(false); }
  }

  const ready = mobileNumber(phone) && consent && !waiting && !off && !demo;
  return (
    <Card>
      <Way icon="call" title={t(lang, "cbTitle")} note={t(lang, "cbRecommended")} />
      <T>{t(lang, "cbNote")}</T>
      <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 10 }}>
        <T weight="semibold" size={20} style={{ paddingBottom: 11 }}>+91</T>
        <View style={{ flex: 1 }}>
          <Field label={t(lang, "cbPhone")} value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" maxLength={16} style={{ fontSize: 20 }} />
        </View>
      </View>
      <Pressable accessibilityRole="checkbox" accessibilityLabel={t(lang, "cbConsent")} accessibilityState={{ checked: consent }} onPress={() => setConsent((v) => !v)}
        style={{ flexDirection: "row", gap: 10, minHeight: 44 }}>
        <Ionicons name={consent ? "checkbox" : "square-outline"} size={26} color={color.road} /><T style={{ flex: 1 }}>{t(lang, "cbConsent")}</T>
      </Pressable>
      <Button icon="call" label={t(lang, asking ? "cbRequesting" : "cbAsk")} disabled={!ready || asking} onPress={() => void ask()} style={{ minHeight: 58 }} />
      {off ? <Notice text={t(lang, "cbOff")} />
        : demo ? <Notice text={t(lang, "cbDemo")} />
        : view ? <Notice kind={view.bad ? "error" : "info"} text={t(lang, view.text)} />
        : ready && !asking ? <T tone={color.soft}>{t(lang, "cbReady")}</T> : null}
      {waiting && view && <T size={15} tone={color.soft}>{`${t(lang, "cbWait")} ${clock(view.until - now)}`}</T>}
    </Card>
  );
}

/** The helpline to call oneself, and WhatsApp once it is set up on the server. */
export function OtherWays() {
  const [lang] = useLang();
  const [info, setInfo] = useState<CallbackInfo | null>(null);
  useEffect(() => { api.callbackInfo().then(setInfo, () => {}); }, []);
  const go = (url: string) => { Linking.openURL(url).catch(() => {}); };
  return (
    <>
      <Card>
        <Way icon="keypad-outline" title={t(lang, "hlTitle")} />
        <T>{t(lang, "hlNote")}</T>
        <Button kind="quiet" icon="call-outline" label={HELPLINE_SHOWN} onPress={() => go(`tel:${HELPLINE}`)} />
      </Card>
      <Card>
        <Way icon="logo-whatsapp" title={t(lang, "waTitle")} />
        {info?.whatsapp ? (
          <><T>{t(lang, "waNote")}</T><Button kind="quiet" icon="open-outline" label={t(lang, "waOpen")} onPress={() => go(`https://wa.me/${info.whatsapp!.slice(1)}`)} /></>
        ) : <T tone={color.soft}>{t(lang, "waOff")}</T>}
      </Card>
    </>
  );
}

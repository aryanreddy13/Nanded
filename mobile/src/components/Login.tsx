import { useEffect, useState, type ReactNode } from "react";
import { Linking, ScrollView, View } from "react-native";
import { ApiError, BASE, api } from "../lib/api";
import { useCitizen } from "../lib/citizen";
import { t, tm, type Key } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { Button, Field, Header, LinkButton, Notice, T } from "./ui";

const AGAIN_S = 30;
const WHY: Record<number, Key> = { 401: "loginBadCode", 403: "loginTrial", 410: "loginExpired", 422: "errPhone", 429: "loginTooMany" };
const digits = (s: string) => s.replace(/[०-९]/g, (d) => String(d.charCodeAt(0) - 0x966)).replace(/\D/g, "");
/** Ten digits of an Indian mobile number, or null. */
export function indianMobile(typed: string): string | null {
  const d = digits(typed).replace(/^(?:91|0)(?=\d{10}$)/, "");
  return /^[6-9]\d{9}$/.test(d) ? d : null;
}

/** Shows a screen only to a citizen who proved their phone number; the login stands in its place until then. */
export function Guard({ children }: { children: ReactNode }) {
  return useCitizen() ? children : <Login />;
}

/** Two short steps, as on the website: a phone number, then the code sent to it. */
function Login() {
  const [lang] = useLang();
  const [setup, setSetup] = useState<{ enabled: boolean; demo?: boolean } | null>(null);
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [wait, setWait] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ key: Key; detail?: string } | null>(null);

  const ask = () => { setError(null); api.citizenConfig().then(setSetup, () => setError({ key: "errNetwork" })); };
  useEffect(ask, []);
  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait(wait - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  async function run(step: () => Promise<void>) {
    setBusy(true); setError(null);
    try { await step(); } catch (e) {
      if (!(e instanceof ApiError)) setError({ key: "errNetwork" });
      else if (WHY[e.status]) setError({ key: WHY[e.status] });
      else setError({ key: "loginLater", detail: e.twilio ? `Twilio ${e.twilio}` : undefined });
    } finally { setBusy(false); }
  }

  const send = () => run(async () => {
    const number = indianMobile(phone);
    if (!number) { setError({ key: "errPhone" }); return; }
    await api.citizenCode(number);
    setCode(""); setSent(true); setWait(AGAIN_S);
  });
  const verify = () => run(() => api.citizenLogin(indianMobile(phone)!, digits(code)));

  return (
    <View style={{ flex: 1 }}>
      <Header picker />
      <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ padding: 20, paddingTop: 32, paddingBottom: 40, gap: 18 }}>
        <View style={{ gap: 8 }}>
          <T accessibilityRole="header" weight="bold" size={34}>{t(lang, sent ? "loginCodeTitle" : "loginTitle")}</T>
          <T tone={color.soft}>{sent ? `${t(lang, "loginSentTo")} +91 ${indianMobile(phone)}` : t(lang, "loginSub")}</T>
        </View>
        {setup && !setup.enabled ? <Notice kind="info" text={t(lang, "loginOff")} /> : sent ? (
          <Field label={t(lang, "loginCode")} value={code} onChangeText={setCode} keyboardType="number-pad" autoComplete="one-time-code" textContentType="oneTimeCode" maxLength={10} style={{ fontSize: 24, letterSpacing: 6 }} />
        ) : (
          <Field label={`${t(lang, "loginPhone")} (+91)`} value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" maxLength={16} style={{ fontSize: 20 }} />
        )}
        {error && <Notice text={[t(lang, error.key), error.key === "errNetwork" ? `Server: ${BASE}` : error.detail].filter(Boolean).join("\n")} />}
        {!setup && error?.key === "errNetwork" && <Button kind="quiet" icon="refresh" label={tm(lang, "callSarvamRetry")} onPress={ask} />}
        {setup?.enabled && (
          <Button label={t(lang, busy ? "loginWait" : sent ? "loginVerify" : "loginSend")} style={{ minHeight: 56 }}
            disabled={busy || (sent ? digits(code).length < 4 : !phone.trim())} onPress={() => void (sent ? verify() : send())} />
        )}
        {sent && (
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <LinkButton label={t(lang, "loginChange")} disabled={busy} onPress={() => { setSent(false); setError(null); }} />
            {wait > 0 ? <T tone={color.soft}>{t(lang, "loginAgain")} ({wait})</T> : <LinkButton label={t(lang, "loginAgain")} disabled={busy} onPress={() => void send()} />}
          </View>
        )}
        {setup?.demo && <Button kind="quiet" label={t(lang, "loginDemo")} disabled={busy} onPress={() => void run(api.citizenDemo)} />}
        <T size={15} tone={color.soft}>{t(lang, "loginPrivacy")}</T>
        <EmergencyLine />
      </ScrollView>
    </View>
  );
}

/** Calling for help never needs a login. */
export function EmergencyLine() {
  const [lang] = useLang();
  return (
    <View style={{ borderTopWidth: 1, borderColor: color.line, paddingTop: 16, gap: 10 }}>
      <T weight="semibold">{t(lang, "homeEmergency")}</T>
      {([["108", "home108"], ["112", "home112"]] as const).map(([n, k]) => (
        <Button key={n} kind="danger" icon="call" label={t(lang, k)} style={{ justifyContent: "flex-start" }} onPress={() => { Linking.openURL(`tel:${n}`).catch(() => {}); }} />
      ))}
    </View>
  );
}

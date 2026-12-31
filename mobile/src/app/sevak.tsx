import { randomUUID } from "expo-crypto";
import { router } from "expo-router";
import { useRef, useState } from "react";
import { KeyboardAvoidingView, Linking, Platform, ScrollView, StyleSheet, TextInput, View, type ScrollViewInstance } from "react-native";
import { Button, Card, Field, Header, Notice, T, Top } from "../components/ui";
import { ApiError, api, type SevakChatOut } from "../lib/api";
import { carryToRegister } from "../lib/carry";
import { t, type Lang } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color, font } from "../lib/theme";

interface Turn {
  from: "citizen" | "assistant";
  text: string;
  out?: SevakChatOut;
}

const MAX_SEVAK_CHARS = 500;
const WELCOME: Record<Lang, string> = {
  en: "Hello! Welcome to the Nyaya Setu Grievance Portal. I am Sevak, here to help you.",
  hi: "नमस्ते! न्याय सेतु शिकायत निवारण पोर्टल में आपका स्वागत है। मैं सेवक हूँ, आपकी मदद के लिए यहाँ हूँ।",
  mr: "नमस्कार! न्याय सेतू तक्रार निवारण पोर्टलवर आपले स्वागत आहे. मी सेवक आहे, तुमच्या मदतीसाठी येथे आहे.",
};

/** Sevak: typed Q&A, status check with masked token support, the numbers to call in an emergency, and carry-over to Register.
 * `onLogin` stands in for the other screens before the login: there is nowhere else to go yet. */
export default function SevakScreen({ onLogin }: { onLogin?: () => void }) {
  const go = (to: "/register" | "/track") => (onLogin ? onLogin() : router.navigate(to));
  const [lang] = useLang();
  const [sessionId] = useState(randomUUID);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scroll = useRef<ScrollViewInstance>(null);

  async function ask(text: string, opts: { gid?: string; token?: string; hideCitizenBubble?: boolean } = {}) {
    const clean = text.trim().slice(0, MAX_SEVAK_CHARS);
    if (!clean || busy) return;
    setBusy(true);
    setError(null);
    if (!opts.hideCitizenBubble) {
      setTurns((prev) => [...prev, { from: "citizen", text: clean }]);
      setInput("");
    }
    try {
      const out = await api.sevakChat({
        session_id: sessionId,
        message: clean,
        language: lang,
        ...(opts.gid ? { grievance_id: opts.gid } : {}),
        ...(opts.token ? { case_token: opts.token } : {}),
      });
      setTurns((prev) => [...prev, { from: "assistant", text: out.reply, out }]);
    } catch (e) {
      const msg = e instanceof ApiError && e.message ? e.message : t(lang, "errNetwork");
      setError(msg);
      setTurns((prev) => [...prev, {
        from: "assistant",
        text: msg,
        out: {
          reply: msg, language: lang, intent: "fallback", actions: ["register", "track", "sos"],
          needs_token: false, token_invalid: false, status_restricted: false, emergency: false, fallback: true, demo_data: true,
        },
      }]);
    } finally {
      setBusy(false);
      if (opts.token) setTokenInput("");
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <Header />
      <ScrollView
        ref={scroll}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ paddingBottom: 24, flexGrow: 1, backgroundColor: color.ground }}
        onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}
      >
        <Top small title={t(lang, "sevakTitle")} note={`${t(lang, "sevakSub")} (${t(lang, "sevakDemoNote")})`}>
          {onLogin && <Button kind="quiet" icon="arrow-back" label={t(lang, "loginTitle")} style={{ marginTop: 12, alignSelf: "flex-start" }} onPress={onLogin} />}
        </Top>
        <View style={s.body}>
          <Card>
            <T>{WELCOME[lang]}</T>
          </Card>

          {turns.map((m, i) => (
            m.from === "citizen" ? (
              <View key={i} style={s.citizenBubble}>
                <T tone={color.white}>{m.text}</T>
              </View>
            ) : (
              <Card key={i}>
                <T>{m.text}</T>

                {m.out?.status_card && (
                  <View style={s.statusBox}>
                    <T weight="bold">{m.out.status_card.grievance_id} · {m.out.status_card.status_label}</T>
                    {!!m.out.status_card.department && (
                      <T size={14}>{m.out.status_card.department}{m.out.status_card.taluka ? ` · ${m.out.status_card.taluka}` : ""}</T>
                    )}
                    <T size={13} tone={color.soft}>{t(lang, m.out.status_card.rework_due_at ? "originalDeadline" : "due")} {m.out.status_card.due_at.slice(0, 10)}{m.out.status_card.rework_due_at ? ` · ${t(lang, "reworkDeadline")} ${m.out.status_card.rework_due_at.slice(0, 10)}` : ""} · {t(lang, "sevakNoPromise")}</T>
                    {m.out.status_card.history.map((h, j) => (
                      <T key={j} size={13} tone={color.soft}>{h.status_label} · {h.at.slice(0, 10)}</T>
                    ))}
                  </View>
                )}

                {m.out?.needs_token && m.out.grievance_id && (
                  <View style={{ gap: 8 }}>
                    <Field
                      label={t(lang, "sevakTokenLabel")}
                      value={tokenInput}
                      onChangeText={setTokenInput}
                      secureTextEntry
                      autoCapitalize="none"
                      autoCorrect={false}
                      maxLength={100}
                    />
                    <Button
                      label={t(lang, "sevakTokenSubmit")}
                      disabled={busy || !tokenInput.trim()}
                      onPress={() => void ask(`Check status ${m.out!.grievance_id}`, { gid: m.out!.grievance_id!, token: tokenInput.trim(), hideCitizenBubble: true })}
                    />
                  </View>
                )}

                {m.out && (m.out.actions.length > 0 || m.out.emergency) && (
                  <View style={{ gap: 8 }}>
                    {m.out.actions.includes("register") && (
                      <Button
                        kind="act"
                        label={t(lang, "sevakRegisterBtn")}
                        onPress={() => {
                          carryToRegister(m.out?.carry_text || "");
                          go("/register");
                        }}
                      />
                    )}
                    {m.out.actions.includes("track") && (
                      <Button kind="quiet" label={t(lang, "sevakTrackBtn")} onPress={() => go("/track")} />
                    )}
                    {(m.out.actions.includes("sos") || m.out.emergency) && (
                      <>
                        <Button kind="danger" icon="call" label={t(lang, "call108")} onPress={() => { Linking.openURL("tel:108").catch(() => {}); }} />
                        <Button kind="danger" icon="call" label={t(lang, "call112")} onPress={() => { Linking.openURL("tel:112").catch(() => {}); }} />
                      </>
                    )}
                  </View>
                )}
              </Card>
            )
          ))}

          {busy && <T weight="semibold" tone={color.soft}>{t(lang, "typing")}</T>}
          {error && <Notice text={error} />}
        </View>
      </ScrollView>

      <View style={s.composer}>
        <TextInput
          value={input}
          onChangeText={setInput}
          maxLength={MAX_SEVAK_CHARS}
          accessibilityLabel={t(lang, "sevakPlaceholder")}
          placeholder={t(lang, "sevakPlaceholder")}
          placeholderTextColor={color.soft}
          style={s.input}
          onSubmitEditing={() => void ask(input)}
        />
        <Button label={t(lang, "sevakSend")} disabled={busy || !input.trim()} onPress={() => void ask(input)} />
      </View>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  body: { padding: 18, gap: 14, flexGrow: 1 },
  citizenBubble: { alignSelf: "flex-end", maxWidth: "85%", backgroundColor: color.road, borderRadius: 16, paddingHorizontal: 14, paddingVertical: 10 },
  statusBox: { borderTopWidth: 1, borderColor: color.line, paddingTop: 10, gap: 4 },
  composer: { flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: color.white, padding: 10, borderTopWidth: 1, borderColor: color.line },
  input: { flex: 1, minHeight: 44, paddingHorizontal: 10, fontFamily: font.regular, fontSize: 16, color: color.ink },
});

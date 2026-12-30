import Ionicons from "@expo/vector-icons/Ionicons";
import { requestRecordingPermissionsAsync, setAudioModeAsync } from "expo-audio";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState, type ComponentType, type Ref } from "react";
import { Platform, ScrollView, StyleSheet, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { WebView, type WebViewMessageEvent, type WebViewProps } from "react-native-webview";

type WebViewHandle = { injectJavaScript: (script: string) => void };
const SafeWebView = WebView as unknown as ComponentType<WebViewProps & { ref?: Ref<WebViewHandle> }>;
import { Bubble, saidIn, type Msg, type Shown } from "../components/Bubble";
import { CallMeNow, OtherWays, Way } from "../components/CallMeNow";
import { Choices } from "../components/Choices";
import { Emergency } from "../components/Emergency";
import { People } from "../components/SameProblem";
import { Receipt } from "../components/Receipt";
import { Guard } from "../components/Login";
import { AskSevak, Button, Card, Field, LinkButton, Notice, T, Top } from "../components/ui";
import { ApiError, api, type CallAnswer, type CallTurn, type Help, type QuestionChoices } from "../lib/api";
import { play, useVoice } from "../lib/audio";
import { citizen } from "../lib/citizen";
import { t, tm, type Key } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";

const VOICE_BASE = (process.env.EXPO_PUBLIC_VOICE_URL ?? "").replace(/\/+$/, "");

function getTrustedOrigin(base: string): string {
  try {
    return new URL(base).origin;
  } catch {
    return base;
  }
}

const TRUSTED_ORIGIN = getTrustedOrigin(VOICE_BASE);

/** Auto-start the Sarvam call once inside the WebView and forward End Call back to React Native. */
const INJECT_BOOTSTRAP = `
(function() {
  if (window.__nyayaBootstrapped) return;
  window.__nyayaBootstrapped = true;
  function wire() {
    var endBtn = document.getElementById('btnEnd');
    if (endBtn && !endBtn.__nyayaWired) {
      endBtn.__nyayaWired = true;
      endBtn.addEventListener('click', function() {
        setTimeout(function() {
          if (window.ReactNativeWebView) {
            window.ReactNativeWebView.postMessage(JSON.stringify({ type: 'nyaya-voice-ended' }));
          }
        }, 80);
      });
    }
    var startBtn = document.getElementById('btnStart');
    if (startBtn && !startBtn.hidden && !window.__nyayaAutoStarted) {
      window.__nyayaAutoStarted = true;
      startBtn.click();
    }
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', wire);
  } else {
    wire();
  }
})();
true;
`;

const INJECT_CLEANUP = `
try { window.dispatchEvent(new Event('pagehide')); } catch (e) {}
true;
`;

export default function Page() {
  return <Guard><Call /></Guard>;
}

/** Seva Sathi in four ways: a call to the citizen's own phone, the helpline, WhatsApp, and talking online with the live
 *  Sarvam agent (EXPO_PUBLIC_VOICE_URL, an https address of voice_integration). The built-in call stays as a fallback. */
export function Call({ live = Boolean(VOICE_BASE) }: { live?: boolean }) {
  const [lang] = useLang();
  const [starting, setStarting] = useState(false);
  const [callUrl, setCallUrl] = useState<string | null>(null);
  const [voiceErr, setVoiceErr] = useState<string | null>(null);
  const [showFallback, setShowFallback] = useState(false);
  const inFlight = useRef(false);
  const webviewRef = useRef<WebViewHandle>(null);

  const endInAppCall = useCallback(() => {
    try {
      webviewRef.current?.injectJavaScript(INJECT_CLEANUP);
    } catch { /* ignore when already unmounted */ }
    setCallUrl(null);
    setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }).catch(() => {});
  }, []);

  // Ensure mic/audio/WebSocket are always released when leaving this screen.
  useFocusEffect(
    useCallback(() => {
      return () => {
        if (callUrl) endInAppCall();
      };
    }, [callUrl, endInAppCall]),
  );

  useEffect(() => {
    return () => {
      setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }).catch(() => {});
    };
  }, []);

  async function startSarvamCall() {
    if (inFlight.current || callUrl) return;
    inFlight.current = true;
    setStarting(true);
    setVoiceErr(null);
    try {
      if (!TRUSTED_ORIGIN.startsWith("https://") && Platform.OS !== "web") {
        setVoiceErr(tm(lang, "callSarvamErr"));
        return;
      }
      const perm = await requestRecordingPermissionsAsync();
      if (!perm.granted) {
        setVoiceErr(t(lang, "errMic"));
        return;
      }
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      const res = await fetch(`${VOICE_BASE}/voice/mobile/session`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: lang }),
      });
      if (!res.ok) throw new Error("SESSION_FAILED");
      const data = (await res.json()) as { call_url?: string };
      if (!data?.call_url || !data.call_url.startsWith(`${TRUSTED_ORIGIN}/`)) {
        throw new Error("INVALID_CALL_URL");
      }
      setCallUrl(data.call_url);
    } catch {
      setVoiceErr(tm(lang, "callSarvamErr"));
      setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }).catch(() => {});
    } finally {
      setStarting(false);
      inFlight.current = false;
    }
  }

  function onWebViewMessage(ev: WebViewMessageEvent) {
    try {
      const msg = JSON.parse(ev.nativeEvent.data) as { type?: string };
      if (msg?.type === "nyaya-voice-ended") {
        endInAppCall();
        router.push("/register");
      }
    } catch { /* ignore non-JSON messages */ }
  }

  if (callUrl) {
    return (
      <SafeAreaView style={s.fullScreen} edges={["top"]}>
        <View style={s.callBar}>
          <View style={s.callBarTitle}>
            <Ionicons name="mic" size={18} color={color.white} />
            <T weight="bold" size={16} tone={color.white} numberOfLines={1}>
              {tm(lang, "callSarvamTitle")}
            </T>
          </View>
          <Button
            kind="stop"
            icon="call"
            label={t(lang, "stopMic")}
            onPress={() => {
              endInAppCall();
              router.push("/register");
            }}
            style={s.barEndBtn}
          />
        </View>
        <SafeWebView
          ref={webviewRef}
          testID="seva-sathi-webview"
          source={{ uri: callUrl }}
          style={s.webview}
          originWhitelist={[TRUSTED_ORIGIN]}
          onShouldStartLoadWithRequest={(req: { url: string }) =>
            req.url === "about:blank" || req.url.startsWith(`${TRUSTED_ORIGIN}/`)
          }
          javaScriptEnabled
          domStorageEnabled
          allowsInlineMediaPlayback
          mediaPlaybackRequiresUserAction={false}
          mediaCapturePermissionGrantType="grantIfSameHostElseDeny"
          mixedContentMode="never"
          setSupportMultipleWindows={false}
          androidLayerType="hardware"
          injectedJavaScript={INJECT_BOOTSTRAP}
          onMessage={onWebViewMessage}
          onError={() => {
            endInAppCall();
            setVoiceErr(tm(lang, "callSarvamErr"));
          }}
        />
      </SafeAreaView>
    );
  }

  return (
    <View style={{ flex: 1 }}>
    <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ paddingBottom: 96 }}>
      <Top title={tm(lang, "callSarvamTitle")} note={tm(lang, "voiceAgentSub")} />
      <View style={{ padding: 20, gap: 18 }}>
        <CallMeNow />
        <OtherWays />
        <Card>
          <Way icon="mic-outline" title={t(lang, "onTitle")} />
          <T>{t(lang, live ? "onNote" : "onOff")}</T>
          {live && <View style={s.badge}>
            <T size={12} weight="semibold" tone={color.roadDeep}>{tm(lang, "voiceAgentBadge")}</T>
          </View>}
          {voiceErr && <Notice kind="error" icon="alert-circle-outline" text={voiceErr} />}
          {live && <Button
            kind="quiet"
            icon="mic"
            label={tm(lang, starting ? "callSarvamConnecting" : voiceErr ? "callSarvamRetry" : "callSarvamBtn")}
            disabled={starting}
            onPress={() => void startSarvamCall()}
            style={{ minHeight: 58 }}
          />}
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 12 }}>
            <LinkButton label={tm(lang, "callBackRegister")} onPress={() => router.push("/register")} />
            <LinkButton label={tm(lang, "callTrack")} onPress={() => router.push("/track")} />
          </View>
        </Card>

        <Button
          kind="quiet"
          icon={showFallback ? "chevron-up" : "call-outline"}
          label={tm(lang, showFallback ? "callHideFallback" : "callUseFallback")}
          onPress={() => setShowFallback((v) => !v)}
        />
        {showFallback && <BuiltInCall />}
      </View>
    </ScrollView>
    <AskSevak />
    </View>
  );
}

/** A conversation with our own server, by voice or typing: no phone line and no outside voice service. */
function BuiltInCall() {
  const [lang] = useLang();
  const [phone, setPhone] = useState(() => citizen.get()?.phone ?? "");
  const [text, setText] = useState("");
  const [callId, setCallId] = useState<string | null>(null);
  const [lines, setLines] = useState<Msg[]>([]);
  const [turnInfo, setTurnInfo] = useState<QuestionChoices & { ready?: boolean; same?: CallTurn["same"] }>({});
  const [done, setDone] = useState<CallTurn | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Key | null>(null);
  const [spoken, setSpoken] = useState(lang);
  const [urgent, setUrgent] = useState<{ draftId: string; help?: Help | null } | null>(null);
  const { recording, toggle } = useVoice();

  async function run(action: () => Promise<void>, refused: Key = "errGeneric") {
    setBusy(true); setError(null);
    try { await action(); } catch (e) {
      setError(e instanceof ApiError ? (e.status === 422 ? refused : "errGeneric") : "errNetwork");
    } finally { setBusy(false); }
  }

  function heard(message: string, b64: string | null, ref_?: string): Msg {
    const sound = b64 ? { b64 } : null;
    if (sound) play(sound).catch(() => {});
    return { from: "assistant", text: message, sound, ref_ };
  }

  const start = () => run(async () => {
    const c = await api.missedCall(phone.trim(), lang);
    setCallId(c.session_id);
    setSpoken(lang);
    setLines([heard(c.prompt, c.prompt_audio_b64, "welcome")]);
  }, "errPhone");

  const turn = (b: CallAnswer, shown?: Shown) => run(async () => {
    if (!callId) return;
    const r = await api.callTurn(callId, lang, b);
    setSpoken(lang);
    const own = r.transcript ?? b.text;
    const said = shown ?? (own ? { text: own, words: own } : null);
    const reply = heard(r.reply_text, r.reply_audio_b64, r.reply_ref);
    if (r.emergency && r.draft_id) setUrgent({ draftId: r.draft_id, help: r.help });
    setLines((l) => [...l, ...(said ? [{ from: "citizen" as const, ...said, voice: Boolean(b.audio) }] : []), reply]);
    setTurnInfo({ ...r, ready: r.ready_to_confirm });
    if (r.submitted) setDone(r);
    if (b.text) setText("");
  });

  const hearStatus = () => run(async () => {
    if (!callId) return;
    const s = await api.callStatus(callId);
    const line = heard(s.status_text, s.status_audio_b64, "status");
    setLines((l) => [...l, line]);
  });

  useEffect(() => {
    if (!callId || busy || recording || spoken === lang) return;
    setSpoken(lang);
    void run(async () => {
      const c = await api.callLanguage(callId, lang, [...new Set(lines.flatMap((l) => l.ref_ ?? []))]);
      const line = heard(c.prompt, c.prompt_audio_b64, lines.at(-1)?.ref_);
      setLines((l) => [...saidIn(lang, l.slice(0, -1), c), line]);
      if (c.taluka_options) setTurnInfo((was) => ({ ...c, ready: was.ready }));
    });
  }, [callId, busy, recording, spoken, lang]);

  async function speak() {
    setError(null);
    try {
      const audio = await toggle();
      if (audio) await turn({ audio });
    } catch { setError("errMic"); }
  }

  return (
    <View style={{ gap: 18 }}>
      {!callId && (
        <Card>
          <T weight="bold" size={18}>{t(lang, "callTitle")}</T>
          <Field label={t(lang, "callPhone")} value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" maxLength={20} />
          <Button icon="call" label={t(lang, "callStart")} disabled={busy || !phone.trim()} onPress={() => void start()} />
          <T size={13} tone={color.soft}>{t(lang, "callDemo")}</T>
        </Card>
      )}
      {callId && urgent && <Emergency sessionId={callId} draftId={urgent.draftId} help={urgent.help} phone={phone} onHelp={(help) => setUrgent((u) => u && { ...u, help })} />}
      {lines.map((l, i) => <Bubble key={i} {...l} />)}
      {error && <Notice text={t(lang, error)} />}
      {callId && !done && (
        <Card>
          <Button kind={recording ? "stop" : "act"} icon={recording ? "stop" : "mic"} label={t(lang, recording ? "stopMic" : "mic")} disabled={busy} onPress={() => void speak()} style={{ minHeight: 64 }} />
          {turnInfo.same && (
            <>
              <People n={turnInfo.same.people} lang={lang} />
              {([["same", turnInfo.same.kind === "mine" ? "smDetails" : "smJoin", "primary"], ["i need help", "smHelp", "danger"], ["different", "smDifferent", "quiet"]] as const).map(([words, key, kind]) => (
                <Button key={words} kind={kind} label={t(lang, key)} disabled={busy || recording} onPress={() => void turn({ text: words }, { text: t(lang, key), key_: key })} />
              ))}
            </>
          )}
          <Choices choices={turnInfo} busy={busy || recording} onAnswer={(a, shown) => void turn({ text: a }, shown)}
            onNotListed={() => void turn({ confirm: true, not_listed: true })} />
          <Field label={t(lang, "callType")} value={text} onChangeText={setText} maxLength={2000} />
          <Button kind="quiet" label={t(lang, "send")} disabled={busy || recording || !text.trim()} onPress={() => void turn({ text: text.trim() })} />
          {turnInfo.ready && <Button label={t(lang, "confirm")} disabled={busy || recording} onPress={() => void turn({ confirm: true })} />}
        </Card>
      )}
      {done?.grievance_id && (
        <>
          <Receipt id={done.grievance_id} token={done.case_token} people={done.people} />
          <Button icon="volume-high" label={t(lang, "callStatus")} disabled={busy} onPress={() => void hearStatus()} />
        </>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  fullScreen: { flex: 1, backgroundColor: "#0d1f19" },
  callBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 14,
    paddingVertical: 10,
    backgroundColor: "#0d1f19",
    borderBottomWidth: 1,
    borderBottomColor: "rgba(255,255,255,0.12)",
    gap: 10,
  },
  callBarTitle: { flexDirection: "row", alignItems: "center", gap: 8, flex: 1 },
  barEndBtn: { minHeight: 40, paddingHorizontal: 14, paddingVertical: 6 },
  webview: { flex: 1, backgroundColor: "#0d1f19" },
  badge: { alignSelf: "flex-start", backgroundColor: color.roadTint, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999 },
});

import * as ImagePicker from "expo-image-picker";
import { useEffect, useRef, useState } from "react";
import { AppState, Linking, Pressable, StyleSheet, View } from "react-native";
import { api, type Help, type SosType, type Spot } from "../lib/api";
import { t, type Key } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { whereAmI } from "../lib/where";
import { Button, Field, LinkButton, Notice, T } from "./ui";

const HOLD_MS = 2_000;
const COUNTDOWN_S = 10;
const SOS_TYPES: SosType[] = ["Fire", "Injury", "Attack", "Electric", "Other"];

type Phase = "idle" | "holding" | "countdown" | "sending" | "sent" | "failed" | "aborted" | "cancelled";

/** One-tap SOS: 108/112 visible from second 0; press-and-hold 2 s -> 10 s countdown -> send without draft_id. */
export function SosPanel({ sessionId, spot = null }: { sessionId: string; spot?: Spot | null }) {
  const [lang] = useLang();
  const [phase, setPhase] = useState<Phase>("idle");
  const [holdPct, setHoldPct] = useState(0);
  const [secondsLeft, setSecondsLeft] = useState(COUNTDOWN_S);
  const [help, setHelp] = useState<Help | null>(null);
  const [sosType, setSosType] = useState<SosType | "">("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [photoUri, setPhotoUri] = useState<string | null>(null);
  const [cameraDenied, setCameraDenied] = useState(false);
  const [updateMsg, setUpdateMsg] = useState<Key | null>(null);
  const [busy, setBusy] = useState(false);

  const holdTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const holdTick = useRef<ReturnType<typeof setInterval> | null>(null);
  const countTimer = useRef<ReturnType<typeof setInterval> | null>(null);
  const phaseRef = useRef<Phase>(phase);
  phaseRef.current = phase;

  function clearHold() {
    if (holdTimer.current) { clearTimeout(holdTimer.current); holdTimer.current = null; }
    if (holdTick.current) { clearInterval(holdTick.current); holdTick.current = null; }
    setHoldPct(0);
  }

  function clearCountdown() {
    if (countTimer.current) { clearInterval(countTimer.current); countTimer.current = null; }
  }

  async function fireSos() {
    clearCountdown();
    setPhase("sending");
    try {
      const at = spot ?? await whereAmI(true);
      const res = await api.sosSend({ session_id: sessionId, language: lang, ...(at ?? {}) });
      setHelp(res);
      setPhase(res.state === "sent" ? "sent" : "failed");
    } catch {
      setHelp({ state: "failed", sent_to: [], has_location: false });
      setPhase("failed");
    }
  }

  function startHold() {
    if (phase === "countdown" || phase === "sending") return;
    clearHold();
    setPhase("holding");
    const started = Date.now();
    holdTick.current = setInterval(() => {
      setHoldPct(Math.min(100, Math.round(((Date.now() - started) / HOLD_MS) * 100)));
    }, 50);
    holdTimer.current = setTimeout(() => {
      clearHold();
      setSecondsLeft(COUNTDOWN_S);
      setPhase("countdown");
    }, HOLD_MS);
  }

  function cancelHold() {
    if (phaseRef.current !== "holding") return;
    clearHold();
    setPhase("idle");
  }

  useEffect(() => {
    if (phase !== "countdown") return;
    clearCountdown();
    countTimer.current = setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          clearCountdown();
          void fireSos();
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearCountdown();
  }, [phase]);

  // Stop countdown if the app backgrounds/closes: alert is not sent yet.
  useEffect(() => {
    const sub = AppState.addEventListener("change", (next) => {
      if (next !== "active" && phaseRef.current === "countdown") {
        clearCountdown();
        setPhase("aborted");
      }
    });
    return () => {
      sub.remove();
      clearHold();
      clearCountdown();
    };
  }, []);

  async function takeSosPhoto() {
    setCameraDenied(false);
    try {
      if (!(await ImagePicker.requestCameraPermissionsAsync()).granted) { setCameraDenied(true); return; }
      const picked = await ImagePicker.launchCameraAsync({ mediaTypes: "images", quality: 0.7, exif: false });
      if (!picked.canceled) setPhotoUri(picked.assets[0].uri);
    } catch {
      setCameraDenied(true);
    }
  }

  async function sendDetails() {
    setBusy(true); setUpdateMsg(null);
    try {
      const at = spot ?? await whereAmI(true);
      const res = await api.sosUpdate({
        session_id: sessionId,
        language: lang,
        alert_id: help?.alert_id,
        sos_type: sosType,
        name: name.trim(),
        phone: phone.trim(),
        photo: photoUri ?? undefined,
        ...(at ?? {}),
      });
      setHelp((prev) => ({ ...res, alert_id: res.alert_id ?? prev?.alert_id }));
      setUpdateMsg(res.state === "sent" ? "detailsSent" : "sosNotSent");
    } catch {
      setUpdateMsg("sosNotSent");
    } finally { setBusy(false); }
  }

  async function sentByMistake() {
    setBusy(true); setUpdateMsg(null);
    try {
      const at = spot ?? await whereAmI();
      const res = await api.sosCancel({ session_id: sessionId, alert_id: help?.alert_id, ...(at ?? {}) });
      setHelp(res);
      if (res.cancelled) setPhase("cancelled");
      else setUpdateMsg("sosNotSent");
    } catch {
      setUpdateMsg("sosNotSent");
    } finally { setBusy(false); }
  }

  return (
    <View style={s.box}>
      {phase !== "countdown" ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={t(lang, "sosButton")}
          disabled={phase === "sending"}
          onPressIn={startHold}
          onPressOut={cancelHold}
          style={({ pressed }) => [s.sosCircle, (pressed || phase === "holding") && s.sosCirclePressed]}
        >
          {phase === "holding" && <View style={[s.holdFill, { height: `${holdPct}%` }]} />}
          <T weight="bold" size={16} tone={color.white} style={s.sosCircleText}>
            {phase === "holding" ? `${t(lang, "sosHolding")}\n${holdPct}%` : t(lang, "sosButton")}
          </T>
        </Pressable>
      ) : (
        <View style={s.countdownBox} accessibilityRole="alert">
          <T weight="bold" size={20} tone={color.white}>{t(lang, "sosCountdown")} {secondsLeft}s</T>
          <View style={s.row}>
            <Button kind="quiet" label={t(lang, "cancel")} style={{ flex: 1 }} onPress={() => { clearCountdown(); setPhase("idle"); }} />
            <Button kind="act" label={t(lang, "sosSendNow")} style={{ flex: 1 }} onPress={() => void fireSos()} />
          </View>
        </View>
      )}
      <T size={13} tone={color.soft} style={{ textAlign: "center" }}>{t(lang, "sosWarning")} ({t(lang, "sosHold")})</T>

      <View style={s.row}>
        <Button kind="danger" icon="call" label={t(lang, "call108")} style={{ flex: 1, minHeight: 50 }} onPress={() => { Linking.openURL("tel:108").catch(() => {}); }} />
        <Button kind="danger" icon="call" label={t(lang, "call112")} style={{ flex: 1, minHeight: 50 }} onPress={() => { Linking.openURL("tel:112").catch(() => {}); }} />
      </View>

      {phase === "aborted" && <Notice kind="info" text={t(lang, "sosAborted")} />}
      {phase === "sending" && <T weight="semibold" tone={color.red}>{t(lang, "locating")}</T>}
      {phase === "failed" && <Notice text={t(lang, "sosNotSent")} />}
      {phase === "cancelled" && <Notice kind="info" text={t(lang, "sosCancelled")} />}

      {phase === "sent" && help && (
        <View style={s.postBox}>
          <T weight="bold" tone={color.red}>
            {t(lang, "alertSent")}: {help.sent_to.map((x) => t(lang, `svc_${x}` as Key)).join(", ")} · {help.has_location ? t(lang, "located") : t(lang, "noLocation")}
          </T>
          <T size={13} tone={color.soft}>{t(lang, "sosType")}</T>
          <View style={s.wrap}>
            {SOS_TYPES.map((tp) => (
              <Button key={tp} kind={sosType === tp ? "danger" : "quiet"} label={t(lang, `sosType_${tp}` as Key)}
                onPress={() => setSosType((cur) => (cur === tp ? "" : tp))} />
            ))}
          </View>
          <Field label={t(lang, "yourName")} value={name} onChangeText={setName} maxLength={80} />
          <Field label={t(lang, "phone")} value={phone} onChangeText={setPhone} keyboardType="phone-pad" maxLength={20} />
          <Button kind="quiet" icon="camera-outline" label={t(lang, "sosPhoto")} onPress={() => void takeSosPhoto()} />
          {photoUri && <T size={13} tone={color.road}>{t(lang, "yourPhoto")} ✓</T>}
          {cameraDenied && <T size={13} tone={color.soft}>{t(lang, "cameraDeniedNote")}</T>}
          <Button kind="primary" label={t(lang, "sendDetails")} disabled={busy || (!sosType && !name.trim() && !phone.trim() && !photoUri)} onPress={() => void sendDetails()} />
          {updateMsg && <Notice kind={updateMsg === "detailsSent" ? "info" : "error"} text={t(lang, updateMsg)} />}
          <LinkButton label={t(lang, "sosMistake")} disabled={busy} onPress={() => void sentByMistake()} />
        </View>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  box: { backgroundColor: color.white, borderRadius: 18, borderWidth: 2, borderColor: color.red, padding: 14, gap: 10 },
  sosCircle: {
    width: 164, height: 164, borderRadius: 82, alignSelf: "center",
    backgroundColor: color.red, borderWidth: 6, borderColor: "#ffd6d3",
    justifyContent: "center", alignItems: "center", paddingHorizontal: 14, overflow: "hidden",
    shadowColor: "#000", shadowOffset: { width: 0, height: 4 }, shadowOpacity: 0.25, shadowRadius: 6, elevation: 6,
  },
  sosCirclePressed: { transform: [{ scale: 0.96 }], borderColor: color.marigold },
  sosCircleText: { textAlign: "center", zIndex: 1 },
  holdFill: { position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: "rgba(0,0,0,0.28)" },
  countdownBox: { backgroundColor: color.red, borderRadius: 14, padding: 14, gap: 10 },
  row: { flexDirection: "row", gap: 8 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  postBox: { backgroundColor: color.redTint, borderRadius: 12, padding: 12, gap: 10 },
});

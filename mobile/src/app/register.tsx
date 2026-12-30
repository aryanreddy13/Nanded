import AsyncStorage from "@react-native-async-storage/async-storage";
import Ionicons from "@expo/vector-icons/Ionicons";
import { randomUUID } from "expo-crypto";
import * as ImagePicker from "expo-image-picker";
import { router } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Switch, TextInput, View, type ScrollViewInstance } from "react-native";
import { Bubble, saidIn, type Msg, type Shown } from "../components/Bubble";
import { Choices } from "../components/Choices";
import { Emergency } from "../components/Emergency";
import { QuestionForm } from "../components/QuestionForm";
import { Receipt } from "../components/Receipt";
import { SchemeOffer } from "../components/SchemeOffer";
import { CallNow, SameCard } from "../components/SameProblem";
import { Journey } from "../components/Journey";
import { Guard } from "../components/Login";
import { AskSevak, Button, Card, Field, LinkButton, Notice, T, Top } from "../components/ui";
import { ApiError, api, type Draft, type PhotoSuggestion, type Spot, type SubmitResult } from "../lib/api";
import type { SameChoice, SameMatch, UrgentReason } from "../../../frontend/src/api/types";
import { onCarriedText } from "../lib/carry";
import { useCitizen } from "../lib/citizen";
import { hush, play, useVoice, type Sound } from "../lib/audio";
import { t, tm, type Key, type Lang } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color, font } from "../lib/theme";
import { whereAmI } from "../lib/where";

const MUTE_KEY = "nyaya.voiceMuted";

/** Register a complaint by talking: type, speak or send a photo, check the draft, then confirm. */
export default function Page() {
  return <Guard><Register /></Guard>;
}

function Register() {
  const [lang, setLang] = useLang();
  const [session, setSession] = useState(randomUUID);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [ideas, setIdeas] = useState<PhotoSuggestion[]>([]);
  const [result, setResult] = useState<SubmitResult | null>(null);
  const [atScheme, setAtScheme] = useState(false);
  const [match, setMatch] = useState<SameMatch | null>(null); // a case that may be about the same problem
  const [done, setDone] = useState<{ note?: string; call?: boolean }>({});
  const [text, setText] = useState("");
  const phone = useCitizen()?.phone ?? ""; // proved at login
  const [anonymous, setAnonymous] = useState(false);
  const [talukaInput, setTalukaInput] = useState("");
  const [landmarkInput, setLandmarkInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cameraDenied, setCameraDenied] = useState(false);
  const [muted, setMuted] = useState(false);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [locState, setLocState] = useState<"unknown" | "checking" | "ok" | "weak" | "denied">("unknown");
  const [words, setWords] = useState<Record<string, string>>({});
  const [shownIn, setShownIn] = useState(lang); // the language the conversation is shown in
  const [registerToo, setRegisterToo] = useState(false);
  const [changing, setChanging] = useState(false);
  const [draftStatus, setDraftStatus] = useState<"idle" | "saved" | "pending">("idle");
  const idemKey = useRef<string>(randomUUID());
  const asked = useRef(false); // the location, once
  const spotUsed = useRef(false);
  const { recording, toggle } = useVoice();
  const scroll = useRef<ScrollViewInstance>(null);

  useEffect(() => {
    api.health().catch(() => {});
    AsyncStorage.getItem(MUTE_KEY).then((v) => setMuted(v === "true")).catch(() => {});
    return onCarriedText((carried) => { if (carried) setText(carried); });
  }, []);

  function applySpot(found: Spot | null) {
    setSpot(found);
    if (!found) setLocState("denied");
    else if (found.accuracy_m != null && found.accuracy_m > 500) setLocState("weak");
    else setLocState("ok");
  }

  function locate(force = false) {
    if (asked.current && !force) return;
    asked.current = true;
    setLocState("checking");
    void whereAmI(force).then(applySpot);
  }

  // The location came after the question about the taluka: answer it.
  useEffect(() => {
    if (!spot || spotUsed.current || busy || recording || !draft || draft.help || result || draft.location.taluka || !draft.missing_details.includes("taluka")) return;
    spotUsed.current = true;
    void run(async () => answered(await api.draft({ ...turn(), text: "", ...spot })));
  }, [spot, busy, recording, draft, result]);

  // The language changed: everything already on the page is said again in it.
  useEffect(() => {
    if (shownIn === lang || busy || recording) return;
    setShownIn(lang);
    if (msgs.length === 0) return;
    setBusy(true); setError(null);
    api.language({ ...turn(), refs: [...new Set(msgs.flatMap((m) => m.ref_ ?? []))] }).then((r) => {
      if (r.draft) setDraft((d) => d && { ...r.draft!, help: d.help });
      setWords(r.words);
      setIdeas((all) => all.map((p) => ({ ...p, label: r.labels[p.category_id] ?? p.label })));
      setMsgs((all) => saidIn(lang, all, r));
    }).catch(() => setError(t(lang, "errNetwork"))).finally(() => setBusy(false));
  }, [lang, shownIn, busy, recording]);

  const add = (...m: Msg[]) => setMsgs((was) => [...was, ...m]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(null); setIdeas([]); setMatch(null);
    try { await action(); } catch (e) {
      setError(e instanceof ApiError && e.message ? e.message : t(lang, e instanceof ApiError ? "errGeneric" : "errNetwork"));
    } finally { setBusy(false); }
  }

  function answered(d: Draft) {
    const sound: Sound | null = d.reply_audio_url ? { url: d.reply_audio_url } : null;
    if (d.language === "mr" || d.language === "hi" || d.language === "en") { if (d.language !== lang) setLang(d.language as Lang); }
    if (d.draft_id) {
      setDraft(d);
      api.tempSaveDraft(d.draft_id, {
        description: d.description,
        category_id: d.category_suggestion?.category_id ?? null,
        taluka: d.location.taluka,
        locality: d.location.locality,
      }, session, idemKey.current).then(() => setDraftStatus("saved")).catch(() => setDraftStatus("pending"));
    }
    setChanging(false);
    if (!d.reply_text) return;
    add({ from: "assistant", text: d.reply_text, sound, ref_: d.reply_ref });
    if (sound && !muted) play(sound).catch(() => {});
  }

  const turn = () => ({ session_id: session, language: lang, draft_id: draft?.draft_id });
  const say = (message: string, shown?: Shown) => {
    locate();
    if (spot) spotUsed.current = true;
    return run(async () => {
      add({ from: "citizen", ...(shown ?? { text: message, words: message }) });
      answered(await api.draft({ ...turn(), text: message, ...spot }));
    });
  };

  function send() {
    const core = text.trim();
    if (!core || busy) return;
    const extras = [
      talukaInput.trim() && `Taluka: ${talukaInput.trim()}`,
      landmarkInput.trim() && `Landmark: ${landmarkInput.trim()}`,
    ].filter(Boolean);
    const composed = extras.length ? `${core}. ${extras.join(", ")}` : core;
    setText("");
    setTalukaInput("");
    setLandmarkInput("");
    void say(composed);
  }

  async function speak() {
    let audio: string | null;
    try { audio = await toggle(); } catch { setError(t(lang, "errMic")); return; }
    if (!audio) return;
    locate();
    await run(async () => {
      const d = await api.draftAudio({ ...turn(), audio, ...spot });
      add({ from: "citizen", voice: true, ...(d.transcript ? { text: d.transcript, words: d.transcript } : { text: t(lang, "voiceNote"), key_: "voiceNote" as const }) });
      answered(d);
    });
  }

  /** `live`: from the camera, so the place and time are the photo's; a gallery picture may be from anywhere. */
  async function photo(live: boolean) {
    // exif: false keeps metadata out of the upload and server re-encodes pixels.
    const options: ImagePicker.ImagePickerOptions = { mediaTypes: "images", quality: 0.7, exif: false };
    let uri: string | undefined;
    setCameraDenied(false);
    try {
      if (live && !(await ImagePicker.requestCameraPermissionsAsync()).granted) throw new Error("camera not allowed");
      const picked = live ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
      if (picked.canceled) return;
      uri = picked.assets[0].uri;
    } catch { setCameraDenied(live); setError(t(lang, "photoAccess")); return; }
    const capturedAt = new Date().toISOString();
    const capSpot = live ? await whereAmI(true) : null;
    if (capSpot) applySpot(capSpot);
    const photoMeta = !live ? t(lang, "fromGallery") : capSpot?.accuracy_m != null
      ? `${t(lang, "locAccuracy")}: ±${Math.round(capSpot.accuracy_m)} m`
      : t(lang, "noLocation");
    await run(async () => {
      add({ from: "citizen", text: "", image: uri, photoMeta });
      const r = await api.photo({ ...turn(), photo: uri, ...(capSpot ?? {}), ...(live ? { captured_at: capturedAt } : {}) });
      const ref_ = r.suggestions[0]?.category_id ? `photo_${r.status}:${r.suggestions[0].category_id}` : `photo_${r.status}`;
      add({ from: "assistant", text: r.message, ref_ });
      setIdeas(r.status === "matches" ? [] : r.suggestions);
    });
  }

  const submit = (more: { allow_unverified_location?: boolean; different?: boolean } = {}) => run(async () => {
    if (!draft) return;
    if (!more.different && !draft.emergency && !draft.shield && !anonymous) { // an emergency waits for nothing
      const found = await api.same({ session_id: session, draft_id: draft.draft_id, language: lang, phone: phone || undefined, ...(spot ? { lat: spot.lat, lon: spot.lon } : {}) }).catch(() => null);
      if (found?.match) { setMatch(found.match); return; }
    }
    try {
      const sent = await api.submit({ draft_id: draft.draft_id, confirm: true, phone: phone || undefined, idempotency_key: idemKey.current, ...(anonymous ? { anonymous } : {}), ...more });
      setDone(sent.resubmission ? { note: t(lang, "smAdded"), call: Boolean(sent.banner) } : {});
      setResult(sent);
    } catch (e) {
      // The rules changed after this draft was shown: ask what they now need, and keep the rest.
      if (!(e instanceof ApiError) || e.code !== "questions") throw e;
      answered(await api.draftAnswers({ session_id: session, draft_id: draft.draft_id, language: lang, answers: {} }));
      return;
    }
    setDraftStatus("idle");
    hush();
  });

  /** What the citizen says about the case that was found. Nothing is linked without this tap. */
  const pick = (choice: SameChoice, reason?: UrgentReason) => {
    if (!draft || !match) return;
    if (choice === "different") { void submit({ different: true, ...(draft.ready_to_confirm ? {} : { allow_unverified_location: true }) }); return; }
    const m = match, id = m.grievance_id, by = { phone: phone || undefined, session_id: session, language: lang }, words = draft.description.trim();
    void run(async () => {
      try {
        if (choice === "same") {
          const r = await api.join(id, { ...by, draft_id: draft.draft_id });
          setResult({ grievance_id: r.grievance_id, status: r.status, people: r.people }); setDone({ note: t(lang, r.first ? "smAdded" : "smJoined") });
        } else if (choice === "help") {
          const r = await api.helpMe(id, { ...by, draft_id: draft.draft_id });
          setResult({ grievance_id: r.grievance_id, status: r.status, people: 1 }); setDone({ note: t(lang, "smOwn").replace("{id}", r.main_case_id), call: true });
        } else {
          const r = await api.addUpdate(id, { ...by, kind: choice, ...(reason ? { reason } : {}), text: words });
          setResult({ grievance_id: id, status: r.status, people: m.people }); setDone({ note: t(lang, choice === "details" ? "smAdded" : r.urgent ? "smUrgentSent" : "smUrgentOnce"), call: r.emergency });
        }
      } catch (e) { setMatch(m); throw e; }
      setDraftStatus("idle"); hush();
    });
  };

  function restart() {
    hush();
    idemKey.current = randomUUID();
    setDraftStatus("idle");
    setSession(randomUUID()); setMsgs([]); setDraft(null); setIdeas([]); setResult(null); setAtScheme(false); setMatch(null); setDone({}); setError(null); setText("");
    setTalukaInput(""); setLandmarkInput(""); setCameraDenied(false);
    setWords({}); setRegisterToo(false); setChanging(false); setAnonymous(false); spotUsed.current = false;
  }

  function mute() {
    if (!muted) hush();
    AsyncStorage.setItem(MUTE_KEY, String(!muted)).catch(() => {});
    setMuted(!muted);
  }

  const opening = msgs.length === 0 && !busy;
  const needPlaceFallback = locState === "denied" || locState === "weak";
  const place = draft && (draft.place_text || [draft.location.locality, draft.location.taluka].filter(Boolean).join(", "));
  const questions = draft?.questions ?? [];
  const missing = (draft?.missing_details ?? []).filter((m) => !questions.some((q) => q.id === m));
  // In an emergency nothing is asked: it can be sent without a place.
  const ready = Boolean(draft && (draft.ready_to_confirm || (draft.help && draft.allow_unverified_location)));

  const composer = !result && (
    <View style={[s.composer, opening && s.composerOpen]}>
      {recording && <T weight="semibold" tone={color.red}>● {t(lang, "listening")}</T>}
      <TextInput multiline maxLength={2000} value={text} onChangeText={setText} accessibilityLabel={t(lang, "placeholder")} placeholder={t(lang, "placeholder")}
        placeholderTextColor={color.soft} style={[s.input, opening && { minHeight: 96, fontSize: 20 }]} />
      {opening && (
        <View style={{ gap: 8 }}>
          <View style={s.row}>
            <T size={13} tone={color.soft} style={{ flex: 1 }}>
              {locState === "ok" && spot?.accuracy_m != null && `${t(lang, "locAccuracy")}: ±${Math.round(spot.accuracy_m)} m`}
              {locState === "checking" && t(lang, "locating")}
              {needPlaceFallback && t(lang, "locWeakOrDenied")}
              {locState === "unknown" && t(lang, "locationNote")}
            </T>
            {locState !== "ok" && <LinkButton label={t(lang, "useLocation")} onPress={() => locate(true)} />}
          </View>
          {needPlaceFallback && (
            <>
              <Field label={t(lang, "talukaField")} value={talukaInput} onChangeText={setTalukaInput} maxLength={80} />
              <Field label={t(lang, "landmarkField")} value={landmarkInput} onChangeText={setLandmarkInput} maxLength={120} />
            </>
          )}
        </View>
      )}
      <View style={s.row}>
        <Button kind={recording ? "stop" : "quiet"} icon={recording ? "stop" : "mic"} label={t(lang, recording ? "stopMic" : "mic")} disabled={busy} onPress={() => void speak()} />
        {!recording && (
          <>
            <IconButton icon="camera-outline" label={t(lang, "takePhoto")} disabled={busy} onPress={() => void photo(true)} />
            <IconButton icon="image-outline" label={t(lang, "choosePhoto")} disabled={busy} onPress={() => void photo(false)} />
          </>
        )}
        <Button kind={opening ? "act" : "primary"} label={t(lang, "send")} disabled={busy || recording || !text.trim()} onPress={send} style={{ marginLeft: "auto" }} />
      </View>
      {cameraDenied && <T size={13} tone={color.soft}>{t(lang, "cameraDeniedNote")}</T>}
      {opening && <T size={14} tone={color.soft}>{t(lang, "photoNote")}</T>}
    </View>
  );

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <View style={{ flex: 1 }}>
      <ScrollView ref={scroll} keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: opening ? 0 : 96, flexGrow: 1, backgroundColor: opening ? color.roadDeep : color.ground }}
        onContentSizeChange={() => { if (opening || atScheme) return; if (draft?.emergency) scroll.current?.scrollTo({ y: 0, animated: true }); else scroll.current?.scrollToEnd({ animated: true }); }}>
        <Top small={!opening} title={t(lang, opening ? "heroTitle" : "title")} note={opening ? t(lang, "heroSub") : undefined}>
          {!opening && (
            <View style={[s.row, { marginTop: 10 }]}>
              <Button kind="quiet" icon="add" label={t(lang, "resetChat")} disabled={busy || recording} onPress={restart} />
              <IconButton icon={muted ? "volume-mute-outline" : "volume-high-outline"} label={t(lang, muted ? "unmuteAutoPlay" : "muteAutoPlay")} onPress={mute} />
            </View>
          )}
        </Top>
        <View style={s.body}>
          {opening && (
            <View style={s.voiceCard}>
              <View style={s.row}>
                <View style={s.voiceIcon}>
                  <Ionicons name="mic" size={24} color={color.white} />
                </View>
                <View style={{ flex: 1, gap: 2 }}>
                  <View style={[s.row, { flexWrap: "wrap" }]}>
                    <T weight="bold" size={18} style={{ flexShrink: 1 }}>{tm(lang, "voiceAgentTitle")}</T>
                    <View style={s.badge}>
                      <T size={11} weight="semibold" tone={color.roadDeep}>{tm(lang, "voiceAgentBadge")}</T>
                    </View>
                  </View>
                  <T size={14} tone={color.soft}>{tm(lang, "voiceAgentSub")}</T>
                </View>
              </View>
              <Button icon="call" label={tm(lang, "voiceAgentBtn")} onPress={() => router.push("/call")} />
            </View>
          )}
          {opening && composer}
          {opening && (
            <View>
              <T weight="semibold" tone={color.white}>{t(lang, "examples")}:</T>
              {(["quick1", "quick2", "quick3"] as Key[]).map((k) => <Pressable key={k} accessibilityRole="button" onPress={() => void say(t(lang, k), { text: t(lang, k), key_: k })} style={s.example}><T weight="semibold" tone={color.white} style={{ textDecorationLine: "underline" }}>{t(lang, k)}</T></Pressable>)}
            </View>
          )}
          {draft?.emergency && <Emergency key={draft.draft_id} sessionId={session} draftId={draft.draft_id} help={draft.help} phone={phone} spot={spot} onHelp={(help) => setDraft((d) => d && { ...d, help })} />}
          {msgs.map((m, i) => <Bubble key={i} {...m} />)}
          {busy && <T weight="semibold" tone={color.soft}>{t(lang, "typing")}</T>}
          {error && <Notice text={error} />}
          {ideas.length > 0 && !result && (
            <View style={{ gap: 8 }}>
              <T size={14} tone={color.soft}>{t(lang, "recommendation")}</T>
              {ideas.map((p) => <Button key={p.category_id} kind="quiet" label={`${p.label} · ${Math.round(p.confidence * 100)}%`} disabled={busy} style={{ justifyContent: "flex-start" }} onPress={() => void say(p.category_id, { text: p.label, id: p.category_id })} />)}
            </View>
          )}
          {draft?.help && !registerToo && !result && <LinkButton label={t(lang, "registerToo")} onPress={() => setRegisterToo(true)} />}
          {match && !result && <SameCard match={match} lang={lang} busy={busy} onPick={pick} />}
          {draft && !result && !match && (!draft.help || registerToo) && (
            <Card>
              <T weight="bold" size={22}>{t(lang, "draft")}</T>
              {draftStatus !== "idle" && <T size={14} tone={color.soft}>{t(lang, draftStatus === "saved" ? "draft_saved" : "draft_waiting")}</T>}
              {draft.shield && <Notice kind="info" icon="shield-checkmark" text={t(lang, "shield")} />}
              <T>{draft.description.split("\n").map((l) => words[l] ?? l).join("\n")}</T>
              {draft.category_suggestion && (
                <Row label={`${t(lang, "category")} (${t(lang, "recommendation")})`} value={draft.category_suggestion.label}>
                  {!draft.category_guess && !draft.category_options?.length && <LinkButton label={t(lang, "wrongCategory")} disabled={busy} onPress={() => void say("not this category", { text: t(lang, "wrongCategoryShown"), key_: "wrongCategoryShown" })} />}
                </Row>
              )}
              {!!place && (
                <Row label={t(lang, "place")} value={place}>
                  {draft.place_from_device && <T size={14} tone={color.soft}>{t(lang, "fromLocation")}</T>}
                  {draft.place_from_device && !changing && <LinkButton label={t(lang, "wrongCategory")} disabled={busy} onPress={() => setChanging(true)} />}
                </Row>
              )}
              {missing.length > 0 && <Row label={t(lang, "missing")} value={missing.map((m) => t(lang, `missing_${m}` as Key) ?? m).join(", ")} />}
              {!spot && draft.missing_details.includes("taluka") && <Button kind="act" icon="location-outline" label={t(lang, "useLocation")} disabled={busy} onPress={() => { asked.current = false; locate(); }} />}
              <Choices choices={{ ...draft, category_guess: ideas.length ? null : draft.category_guess, taluka_options: draft.place_from_device && !changing ? [] : draft.taluka_options }} busy={busy || recording} onAnswer={(a, shown) => void say(a, shown)}
                onNotListed={() => void submit({ allow_unverified_location: true })} />
              {questions.length > 0 && missing.length === 0 && <QuestionForm key={questions.map((q) => q.id).join()} questions={questions} busy={busy || recording}
                onSave={(answers) => void run(async () => answered(await api.draftAnswers({ session_id: session, draft_id: draft.draft_id, language: lang, answers })))} />}
              <View style={s.anon}>
                <View style={{ flex: 1 }}><T weight="semibold">{t(lang, "anonymous")}</T><T size={14} tone={color.soft}>{t(lang, "anonymousNote")}</T></View>
                <Switch accessibilityLabel={t(lang, "anonymous")} value={anonymous} onValueChange={setAnonymous} disabled={busy} trackColor={{ true: color.road, false: "#9aaaa2" }} thumbColor={color.white} />
              </View>
              <Button label={t(lang, "confirm")} disabled={!ready || busy || recording} onPress={() => void submit(draft.ready_to_confirm ? {} : { allow_unverified_location: true })} />
            </Card>
          )}
          {result && done.call && <CallNow lang={lang} />}
          {result && !atScheme && <Receipt id={result.grievance_id} status={result.status} token={result.case_token} people={result.people} note={done.note} />}
          {result && draft && (
            <View onLayout={(e) => { if (atScheme) scroll.current?.scrollTo({ y: e.nativeEvent.layout.y, animated: false }); }}>
              <SchemeOffer key={result.grievance_id} session={session} draftId={draft.draft_id} grievanceId={result.grievance_id} onOpen={setAtScheme} />
            </View>
          )}
        </View>
        {opening && <Journey />}
      </ScrollView>
      <AskSevak />
      </View>
      {!opening && composer}
    </KeyboardAvoidingView>
  );
}

function Row({ label, value, children }: { label: string; value: string; children?: React.ReactNode }) {
  return <View style={s.fact}><T size={14} tone={color.soft}>{label}</T><T weight="semibold">{value}</T>{children}</View>;
}

function IconButton({ icon, label, onPress, disabled }: { icon: React.ComponentProps<typeof Ionicons>["name"]; label: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} disabled={disabled} onPress={onPress} style={({ pressed }) => [s.icon, { opacity: disabled ? 0.45 : pressed ? 0.7 : 1 }]}>
      <Ionicons name={icon} size={24} color={color.roadDeep} />
    </Pressable>
  );
}

const s = StyleSheet.create({
  body: { padding: 20, gap: 18 },
  row: { flexDirection: "row", alignItems: "center", gap: 8 },
  composer: { backgroundColor: color.white, padding: 12, gap: 8, borderTopWidth: 1, borderColor: color.line },
  composerOpen: { borderRadius: 18, borderTopWidth: 0, padding: 14 },
  input: { minHeight: 44, maxHeight: 140, paddingHorizontal: 8, paddingVertical: 8, fontFamily: font.regular, fontSize: 17, color: color.ink, textAlignVertical: "top" },
  example: { minHeight: 42, justifyContent: "center" },
  anon: { flexDirection: "row", alignItems: "center", gap: 14, borderTopWidth: 1, borderColor: color.line, paddingTop: 14 },
  fact: { borderTopWidth: 1, borderColor: color.line, paddingTop: 10 },
  icon: { width: 50, height: 50, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: color.roadTint },
  voiceCard: { backgroundColor: color.white, borderRadius: 18, padding: 16, gap: 12, borderWidth: 1, borderColor: color.line },
  voiceIcon: { width: 46, height: 46, borderRadius: 12, backgroundColor: color.road, alignItems: "center", justifyContent: "center" },
  badge: { backgroundColor: color.roadTint, borderRadius: 8, paddingHorizontal: 8, paddingVertical: 2 },
});

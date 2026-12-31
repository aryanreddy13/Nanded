import AsyncStorage from "@react-native-async-storage/async-storage";
import Ionicons from "@expo/vector-icons/Ionicons";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AppState, BackHandler, KeyboardAvoidingView, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Vibration, View } from "react-native";
import type { Account, NewTasks } from "../../../../frontend/src/api/types";
import { staffText } from "../../../../frontend/src/i18n/staff";
import { MyWork, OfficerCase } from "./OfficerWork";
import { CaseLink, Row, failure } from "./kit";
import { Band, Button, Field, Header, LinkButton, Notice, T } from "../ui";
import { api } from "../../lib/api";
import { beep } from "../../lib/audio";
import { useLang } from "../../lib/lang";
import { officer, useOfficer, type OfficerSession } from "../../lib/officer";
import { staff } from "../../lib/staff";
import { color } from "../../lib/theme";

const REFRESH_MS = 10_000, WORK_MS = 5_000;

/** What a department or the supervisor sees in the app, once logged in. */
export function OfficerScreen({ onLogOut }: { onLogOut: () => void }) {
  const me = useOfficer();
  return me ? <Console key={me.officer_id} me={me} onLogOut={onLogOut} /> : null;
}

export function OfficerLogin({ top }: { /** Stands above the form. */ top?: ReactNode }) {
  const [lang] = useLang();
  const say = (text: string) => staffText(lang, text);
  const [id, setId] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  useEffect(() => { api.accounts().then(setAccounts, () => {}); }, []); // asked again when logging in
  const typed = (all: Account[] | null) => all?.find((a) => a.login_id === id.trim().toUpperCase());
  async function submit() {
    setBusy(true); setError(null);
    try {
      const all = accounts ?? await api.accounts(), account = typed(all);
      setAccounts(all);
      if (!account) { setError("There is no login with this ID."); setBusy(false); return; }
      await api.officerLogin(account.account_id, password);
    } catch (e) { setError(failure(e)); setBusy(false); }
  }
  return (
    <View style={{ flex: 1 }}>
      <Header staff />
      <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ paddingBottom: 60 }}>
        <Band>
        {top}
        <T accessibilityRole="header" weight="bold" tone={color.marigold} size={34} style={{ lineHeight: 42 }}>{say("Department login")}</T>
        <T tone={color.white}>{say("Enter the login ID of your department and its password.")}</T>
        </Band>
        <View style={{ padding: 20, gap: 18 }}>
        <Field label={say("Login ID")} placeholder={say("For example D002")} value={id} onChangeText={setId} autoCapitalize="characters" autoCorrect={false} autoComplete="username" />
        {typed(accounts) && <T weight="semibold" tone={color.roadDeep}>{typed(accounts)!.name}</T>}
        <Field label={say("Password")} value={password} onChangeText={setPassword} secureTextEntry autoCapitalize="none" autoComplete="current-password" onSubmitEditing={() => { if (id.trim() && password) void submit(); }} />
        {error && <Notice text={say(error)} />}
        <Button kind="act" label={say(busy ? "Logging in…" : "Log in")} disabled={busy || !id.trim() || !password} onPress={() => void submit()} />
        </View>
      </ScrollView>
    </View>
  );
}

function Console({ me, onLogOut }: { me: OfficerSession; onLogOut: () => void }) {
  const [lang] = useLang();
  const say = (text: string) => staffText(lang, text);
  const [open, setOpen] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // loads what is shown again
  const [refreshing, setRefreshing] = useState(false);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  useEffect(() => { // other people act on cases too
    const timer = setInterval(() => { if (AppState.currentState !== "background") refresh(); }, REFRESH_MS);
    const back = AppState.addEventListener("change", (v) => { if (v === "active") refresh(); });
    return () => { clearInterval(timer); back.remove(); };
  }, [refresh]);
  useEffect(() => { // the phone's back button closes the case first
    if (!open) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => { setOpen(null); return true; });
    return () => sub.remove();
  }, [open]);
  const pull = <RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); refresh(); setTimeout(() => setRefreshing(false), 700); }} />;

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <Header staff />
      <View style={s.bar}>
        {open ? (
          <><Pressable accessibilityRole="button" accessibilityLabel={say("Back to the list")} hitSlop={8} onPress={() => setOpen(null)} style={s.menu}><Ionicons name="arrow-back" size={24} color={color.white} /></Pressable><T weight="bold" size={20} tone={color.white}>{open}</T></>
        ) : (
          <><T weight="bold" size={20} tone={color.white} style={{ flex: 1 }}>{me.name}</T><LinkButton tone={color.white} label={say("Log out")} onPress={() => { onLogOut(); officer.clear(); }} /></>
        )}
      </View>
      {open && <ScrollView key={open} keyboardShouldPersistTaps="handled" refreshControl={pull} contentContainerStyle={s.body}><OfficerCase id={open} version={version} onChanged={refresh} /></ScrollView>}
      <ScrollView keyboardShouldPersistTaps="handled" refreshControl={pull} style={open ? { display: "none" } : undefined} contentContainerStyle={s.body}>
        <MyWork onOpen={setOpen} version={version} />
      </ScrollView>
      <NewWork me={me.officer_id} onOpen={setOpen} onNew={refresh} />
    </KeyboardAvoidingView>
  );
}

const KIND: Record<string, string> = { assigned: "New case to accept", unidentified: "Choose the department", not_accepted: "Nobody accepted this case", transfer_asked: "A department asks to transfer", confidential_case: "Confidential case", assessment_asked: "Is this your work?", citizen_answered: "The citizen answered", citizen_update: "The citizen added something", citizen_urgent: "Citizen says urgent", citizen_reminder: "The citizen sent a reminder", task_assigned: "Department task", task_transferred: "Task handed to you", task_ready: "Task can start", task_loop: "Your decision is needed" };
/** Two tones, a buzz and a notice when there is new work. */
function NewWork({ me, onOpen, onNew }: { me: string; onOpen: (id: string) => void; onNew: () => void }) {
  const [lang] = useLang();
  const say = (text: string) => staffText(lang, text);
  const [tasks, setTasks] = useState<NewTasks["tasks"]>([]);
  const tell = useRef(onNew); tell.current = onNew;
  useEffect(() => {
    const key = `nyaya.lastTask.${me}`;
    let last: number | null = null, live = true, asking = false;
    async function look() {
      if (asking || AppState.currentState === "background") return;
      asking = true;
      try {
        last ??= Number(await AsyncStorage.getItem(key)) || 0;
        const r = await staff.newTasks(last);
        if (!live) return;
        last = r.latest;
        void AsyncStorage.setItem(key, String(last)).catch(() => {});
        if (r.tasks.length) { setTasks((was) => [...was, ...r.tasks.filter((x) => !was.some((w) => w.id === x.id))]); Vibration.vibrate(300); beep().catch(() => {}); tell.current(); }
      } catch { /* asked again in a moment */ } finally { asking = false; }
    }
    void look();
    const timer = setInterval(() => void look(), WORK_MS);
    return () => { live = false; clearInterval(timer); };
  }, [me]);
  if (!tasks.length) return null;
  return (
    <View testID="new-work" accessibilityRole="alert" style={s.work}>
      <T weight="bold" size={20}>{tasks.every((x) => x.kind.startsWith("citizen_")) ? say("News from citizens") : tasks.length === 1 ? say("New work for you") : `${tasks.length} ${say("new tasks for you")}`}</T>
      {tasks.slice(-5).map((x) => <Row key={x.id}><T>{say(KIND[x.kind] ?? "News about a case")}:</T><CaseLink id={x.grievance_id} onOpen={(id) => { setTasks([]); onOpen(id); }} /></Row>)}
      <Button label={say("Got it")} onPress={() => setTasks([])} />
    </View>
  );
}

const s = StyleSheet.create({
  body: { padding: 20, paddingBottom: 60, gap: 18 },
  bar: { flexDirection: "row", alignItems: "center", gap: 10, backgroundColor: color.roadDeep, paddingHorizontal: 20, minHeight: 54 },
  menu: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 50 },
  work: { position: "absolute", left: 16, right: 16, bottom: 16, backgroundColor: color.roadTint, borderWidth: 2, borderColor: color.road, borderRadius: 18, padding: 18, gap: 10, elevation: 8, shadowColor: color.roadDeep, shadowOpacity: 0.35, shadowRadius: 14, shadowOffset: { width: 0, height: 6 } },
});

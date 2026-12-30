import AsyncStorage from "@react-native-async-storage/async-storage";
import Ionicons from "@expo/vector-icons/Ionicons";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AppState, BackHandler, KeyboardAvoidingView, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Vibration, View } from "react-native";
import type { NewTasks } from "../../../../frontend/src/api/types";
import { MyWork, OfficerCase } from "./OfficerWork";
import { CaseLink, Row, Soft, failure } from "./kit";
import { Button, Field, Header, LinkButton, Notice, T } from "../ui";
import { BASE, api } from "../../lib/api";
import { beep } from "../../lib/audio";
import { officer, useOfficer, type OfficerSession } from "../../lib/officer";
import { staff } from "../../lib/staff";
import { color } from "../../lib/theme";

const REFRESH_MS = 10_000, WORK_MS = 5_000;

/** Everything an officer sees in the app, once logged in: the own work (OfficerWork), for a supervisor too. */
export function OfficerScreen({ onLogOut }: { onLogOut: () => void }) {
  const me = useOfficer();
  return me ? <Console key={me.officer_id} me={me} onLogOut={onLogOut} /> : null;
}

export function OfficerLogin({ top }: { /** Stands above the form. */ top?: ReactNode }) {
  const [id, setId] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit() {
    setBusy(true); setError(null);
    try { await api.officerLogin(id.trim().toUpperCase(), password); } catch (e) { setError(failure(e)); setBusy(false); }
  }
  return (
    <View style={{ flex: 1 }}>
      <Header staff />
      <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={s.body}>
        {top}
        <T accessibilityRole="header" weight="bold" size={34} style={{ lineHeight: 42 }}>Officer login</T>
        <T tone={color.soft}>Use your officer ID, for example D001-O1.</T>
        <Field label="Officer ID" value={id} onChangeText={setId} autoCapitalize="characters" autoCorrect={false} autoComplete="username" />
        <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry autoCapitalize="none" autoComplete="current-password" onSubmitEditing={() => { if (id.trim() && password) void submit(); }} />
        {error && <Notice text={error} />}
        <Button label={busy ? "Logging in…" : "Log in"} disabled={busy || !id.trim() || !password} onPress={() => void submit()} />
        <Soft>Forgot your password? Ask your district administrator to reset it.</Soft>
        <Soft>Server: {BASE}</Soft>
      </ScrollView>
    </View>
  );
}

function Console({ me, onLogOut }: { me: OfficerSession; onLogOut: () => void }) {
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
          <><Pressable accessibilityRole="button" accessibilityLabel="Back to the list" hitSlop={8} onPress={() => setOpen(null)} style={s.menu}><Ionicons name="arrow-back" size={24} color={color.ink} /></Pressable><T weight="bold" size={20}>{open}</T></>
        ) : (
          <><T weight="bold" size={20} style={{ flex: 1 }}>{me.name}</T><LinkButton label="Log out" onPress={() => { onLogOut(); officer.clear(); }} /></>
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

const KIND: Record<string, string> = { assigned: "Case assigned", task_assigned: "Department task", task_transferred: "Task handed to you", task_ready: "Task can start", task_loop: "Your decision is needed" };
/** Two tones, a buzz and a notice when the officer is given work. */
function NewWork({ me, onOpen, onNew }: { me: string; onOpen: (id: string) => void; onNew: () => void }) {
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
      <T weight="bold" size={20}>{tasks.length === 1 ? "New work for you" : `${tasks.length} new tasks for you`}</T>
      {tasks.slice(-5).map((x) => <Row key={x.id}><T>{KIND[x.kind] ?? "Work order"}:</T><CaseLink id={x.grievance_id} onOpen={(id) => { setTasks([]); onOpen(id); }} /></Row>)}
      <Button label="Got it" onPress={() => setTasks([])} />
    </View>
  );
}

const s = StyleSheet.create({
  body: { padding: 20, paddingBottom: 60, gap: 18 },
  bar: { flexDirection: "row", alignItems: "center", gap: 10, backgroundColor: color.marigold, paddingHorizontal: 20, minHeight: 54 },
  menu: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 50 },
  work: { position: "absolute", left: 16, right: 16, bottom: 16, backgroundColor: color.marigold, borderRadius: 18, padding: 18, gap: 10, elevation: 8, shadowColor: color.roadDeep, shadowOpacity: 0.35, shadowRadius: 14, shadowOffset: { width: 0, height: 6 } },
});

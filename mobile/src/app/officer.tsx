import AsyncStorage from "@react-native-async-storage/async-storage";
import Ionicons from "@expo/vector-icons/Ionicons";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, BackHandler, KeyboardAvoidingView, Modal, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Vibration, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import type { NewTasks } from "../../../frontend/src/api/types";
import { CaseMap } from "../components/officer/CaseMap";
import { CaseView } from "../components/officer/CaseView";
import { Hotspots } from "../components/officer/Hotspots";
import { Alerts, Incidents, Ledger, Officers, Overview, Queue, RootCauses, Security, SilentZones, TimeLapse, type SectionId } from "../components/officer/Lists";
import { Policy } from "../components/officer/Policy";
import { Review } from "../components/officer/Review";
import { Departments } from "../components/officer/Tasks";
import { VerificationQueue } from "../components/officer/Verification";
import { CaseLink, Chip, Row, Soft, failure } from "../components/officer/kit";
import { Button, Field, Header, LinkButton, Notice, T } from "../components/ui";
import { BASE, api } from "../lib/api";
import { beep } from "../lib/audio";
import { officer, useOfficer, type OfficerSession } from "../lib/officer";
import { staff } from "../lib/staff";
import { color } from "../lib/theme";

/** The same sections as on the website. */
const NAV: { group: string; sup?: boolean; items: [SectionId, string][] }[] = [
  { group: "Workspace", items: [["overview", "Overview"], ["queue", "Grievances"], ["departments", "Department tasks"], ["hotspots", "Hotspots & Inspections"], ["alerts", "Alerts"]] },
  { group: "Supervision", sup: true, items: [["review", "Review"], ["verification", "Verification"], ["incidents", "Incidents"]] },
  { group: "Patterns", sup: true, items: [["map", "Map"], ["root_causes", "Root causes"], ["silent_zones", "Silent zones"], ["timeline", "Time-lapse"]] },
  { group: "Office", sup: true, items: [["officers", "Officers"], ["policy", "Policy"], ["security", "Security"], ["ledger", "Audit ledger"]] },
];
const REFRESH_MS = 10_000, WORK_MS = 5_000;

export default function OfficerScreen() {
  const me = useOfficer();
  const [notice, setNotice] = useState<string | null>(null);
  return me ? <Console key={me.officer_id} me={me} onNotice={setNotice} /> : <Login notice={notice} />;
}

function Login({ notice }: { notice: string | null }) {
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
        <T accessibilityRole="header" weight="bold" size={34} style={{ lineHeight: 42 }}>Officer login</T>
        <T tone={color.soft}>Use your officer ID, for example D001-O1.</T>
        {notice && <Notice kind="info" text={notice} />}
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

function Console({ me, onNotice }: { me: OfficerSession; onNotice: (n: string | null) => void }) {
  const sup = me.level >= 2;
  const [section, setSection] = useState<SectionId>("overview");
  const [open, setOpen] = useState<string | null>(null);
  const [menu, setMenu] = useState(false);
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
  const go = (to: SectionId) => { setOpen(null); setSection(to); setMenu(false); };
  const name = NAV.flatMap((g) => g.items).find(([id]) => id === section)![1];
  const props = { onOpen: setOpen, version };
  const pull = <RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); refresh(); setTimeout(() => setRefreshing(false), 700); }} />;

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <Header staff />
      <View style={s.bar}>
        {open ? (
          <><Pressable accessibilityRole="button" accessibilityLabel="Back to the list" hitSlop={8} onPress={() => setOpen(null)} style={s.menu}><Ionicons name="arrow-back" size={24} color={color.ink} /></Pressable><T weight="bold" size={20}>{open}</T></>
        ) : (
          <Pressable accessibilityRole="button" accessibilityLabel="Sections" hitSlop={8} onPress={() => setMenu(true)} style={s.menu}><Ionicons name="menu" size={26} color={color.ink} /><T weight="bold" size={20}>{name}</T></Pressable>
        )}
      </View>
      {open && <ScrollView key={open} keyboardShouldPersistTaps="handled" refreshControl={pull} contentContainerStyle={s.body}><CaseView id={open} version={version} onChanged={refresh} /></ScrollView>}
      <ScrollView key={section} keyboardShouldPersistTaps="handled" refreshControl={pull} style={open ? { display: "none" } : undefined} contentContainerStyle={s.body}>
        {section === "overview" && <Overview {...props} sup={sup} onNavigate={go} />}
        {section === "queue" && <Queue {...props} />}
        {section === "departments" && <Departments {...props} me={me.officer_id} />}
        {section === "hotspots" && <Hotspots {...props} sup={sup} />}
        {section === "alerts" && <Alerts {...props} onChanged={refresh} />}
        {section === "review" && <Review {...props} level={me.level} onChanged={refresh} />}
        {section === "verification" && <VerificationQueue {...props} onChanged={refresh} />}
        {section === "incidents" && <Incidents {...props} />}
        {section === "map" && <CaseMap version={version} />}
        {section === "root_causes" && <RootCauses version={version} />}
        {section === "silent_zones" && <SilentZones version={version} />}
        {section === "timeline" && <TimeLapse />}
        {section === "officers" && <Officers version={version} />}
        {section === "policy" && <Policy {...props} onChanged={refresh} />}
        {section === "security" && <Security {...props} />}
        {section === "ledger" && <Ledger version={version} />}
      </ScrollView>
      <NewWork me={me.officer_id} onOpen={(id) => { setMenu(false); setOpen(id); }} onNew={refresh} />
      <Menu me={me} open={menu} section={section} version={version} onClose={() => setMenu(false)} onGo={go} onNotice={onNotice} />
    </KeyboardAvoidingView>
  );
}

function Menu({ me, open, section, version, onClose, onGo, onNotice }: { me: OfficerSession; open: boolean; section: SectionId; version: number; onClose: () => void; onGo: (s: SectionId) => void; onNotice: (n: string | null) => void }) {
  const sup = me.level >= 2;
  const [counts, setCounts] = useState<Partial<Record<SectionId, number>>>({});
  const [domain, setDomain] = useState<string>();
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    const count = (id: SectionId, list: Promise<unknown[]>) => list.then((l) => setCounts((c) => ({ ...c, [id]: l.length })), () => {});
    void count("queue", staff.queue().then((l) => l.filter((r) => r.status !== "CLOSED")));
    void count("alerts", staff.alerts(true));
    if (sup) { void count("review", staff.reviewQueue()); void count("incidents", staff.incidents()); }
    api.health().then((h) => setDomain(h.domain), () => {});
  }, [open, sup, version]);
  async function change(next: string) {
    if (next === domain) return;
    setError(null);
    try {
      const r = await staff.switchDomain(next);
      onNotice(`Switched to ${r.domain} (${r.categories} categories). Log in as a ${r.domain} officer.`);
      officer.clear(); // the other domain has its own officers
    } catch (e) { setError(failure(e)); }
  }
  return (
    <Modal visible={open} animationType="slide" onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: color.white }}>
        <View style={s.top}><View style={{ flex: 1 }}><T weight="bold" size={20}>{me.name}</T><Soft>{me.officer_id}, {sup ? "supervisor" : "officer"}</Soft></View><LinkButton label="Close" onPress={onClose} /></View>
        <ScrollView contentContainerStyle={{ padding: 20, gap: 18 }}>
          {NAV.filter((g) => !g.sup || sup).map((g) => (
            <View key={g.group}>
              <Soft>{g.group}</Soft>
              {g.items.map(([id, label]) => (
                <Pressable key={id} accessibilityRole="menuitem" accessibilityLabel={label} accessibilityState={{ selected: id === section }} onPress={() => onGo(id)} style={[s.item, id === section && { backgroundColor: color.marigold }]}>
                  <T weight="semibold" style={{ flex: 1 }}>{label}</T>{!!counts[id] && <T tone={id === section ? color.ink : color.soft}>{counts[id]}</T>}
                </Pressable>
              ))}
            </View>
          ))}
          {sup && !!domain && <View style={{ gap: 6 }}><Soft>Rules and officers of</Soft><Row>{(["district", "college"] as const).map((d) => <Chip key={d} label={d === "district" ? "District" : "College"} on={domain === d} onPress={() => void change(d)} />)}</Row></View>}
          {error && <Notice text={error} />}
          <Button kind="quiet" icon="log-out-outline" label="Log out" onPress={() => { onNotice(null); officer.clear(); }} />
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

const KIND: Record<string, string> = { assigned: "Case assigned", task_assigned: "Department task", task_transferred: "Task handed to you", task_ready: "Task can start", task_loop: "Your decision is needed" };
/** Two tones, a buzz and a notice when the officer is given work, on every section. */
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
  top: { flexDirection: "row", alignItems: "center", paddingHorizontal: 20, paddingVertical: 12, borderBottomWidth: 1, borderColor: color.line },
  item: { flexDirection: "row", alignItems: "center", minHeight: 48, borderRadius: 10, paddingHorizontal: 12 },
  work: { position: "absolute", left: 16, right: 16, bottom: 16, backgroundColor: color.marigold, borderRadius: 18, padding: 18, gap: 10, elevation: 8, shadowColor: color.roadDeep, shadowOpacity: 0.35, shadowRadius: 14, shadowOffset: { width: 0, height: 6 } },
});

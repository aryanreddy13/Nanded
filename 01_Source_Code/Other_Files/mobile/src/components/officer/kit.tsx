import * as ImagePicker from "expo-image-picker";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Image, Platform, Pressable, StyleSheet, View } from "react-native";
import { ApiError, BASE } from "../../lib/api";
import { named } from "../../lib/i18n";
import { officer } from "../../lib/officer";
import type { Stage, StagedPhoto } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Button, Card, LinkButton, Notice, T } from "../ui";

// The officer screens are in English, as on the website.
export const statusName = (s: string) => named("en", `st_${s}`, sentence(s));
export const sentence = (s: string) => s.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const two = (n: number) => String(n).padStart(2, "0");
/** Indian time, wherever the phone is: shifted by 5:30 and then read as UTC. */
const india = (iso: string) => new Date(new Date(iso).getTime() + 330 * 60_000);
export const when = (iso: string) => { const d = india(iso); return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}, ${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`; };
export const failure = (e: unknown) => (e instanceof ApiError ? sentence(e.message || `refused (${e.status})`) : "The server could not be reached. Try again.");

/** Loads something once and again when `version` changes. What is shown stays until the new answer is there. */
export function useLoad<X>(fetcher: () => Promise<X>, version = 0) {
  const [data, setData] = useState<X | null>(null);
  const [failed, setFailed] = useState(false);
  const latest = useRef(fetcher);
  latest.current = fetcher;
  const live = useRef(true), asked = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++asked.current, current = () => live.current && mine === asked.current; // a late answer to an earlier question is dropped
    try { const d = await latest.current(); if (current()) { setData(d); setFailed(false); } } catch { if (current()) setFailed(true); }
  }, []);
  useEffect(() => { live.current = true; void reload(); return () => { live.current = false; }; }, [reload, version]);
  return { data, failed, reload };
}

export const Soft = ({ children }: { children: ReactNode }) => <T size={15} tone={color.soft}>{children}</T>;
export const Bold = ({ children }: { children: ReactNode }) => <T weight="semibold">{children}</T>;
export const Rec = ({ text = "recommendation" }: { text?: string }) => <T size={13} weight="semibold" tone={color.road}> ({text})</T>;
export const Head = ({ title, note, rec }: { title: string; note?: string; rec?: boolean }) => (
  <View style={{ gap: 4 }}><T accessibilityRole="header" weight="bold" size={26}>{title}{rec && <Rec />}</T>{!!note && <Soft>{note}</Soft>}</View>
);

export function CaseLink({ id, onOpen }: { id: string; onOpen: (id: string) => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`Open ${id}`} hitSlop={8} onPress={() => onOpen(id)} style={{ alignSelf: "flex-start" }}>
      <T weight="semibold" tone={color.road} style={{ textDecorationLine: "underline" }}>{id}</T>
    </Pressable>
  );
}

/** Loading, failed and empty states of a list; shows the list itself once there is something in it. */
export function ListState({ data, failed, reload, empty, children }: { data: unknown[] | null; failed: boolean; reload: () => void; empty: string; children: ReactNode }) {
  if (failed && !data) return <View style={{ gap: 10 }}><Notice text="This list could not be loaded." /><Button kind="quiet" icon="refresh" label="Try again" onPress={reload} /></View>;
  if (!data) return <Soft>Loading…</Soft>;
  if (!data.length) return <Notice kind="info" text={empty} />;
  return <>{children}</>;
}

/** A photo only officers may see: it needs the login, so it cannot be loaded by address alone. */
export function StaffPhoto({ path, name, note }: { path: string; name: string; note?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const headers = { Authorization: `Bearer ${officer.get()?.token ?? ""}` };
  useEffect(() => { // a browser cannot send the login with an image, so there it is fetched first
    if (Platform.OS !== "web") return;
    let made: string | null = null, live = true;
    fetch(BASE + path, { headers }).then(async (r) => { if (!r.ok) throw new Error(); const b = await r.blob(); if (live) setUrl(made = URL.createObjectURL(b)); }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path]);
  const source = Platform.OS === "web" ? (url ? { uri: url } : null) : { uri: BASE + path, headers };
  return (
    <View style={{ gap: 4 }}>
      {failed ? <Soft>This photo could not be loaded.</Soft> : source && <Image accessible accessibilityRole="image" accessibilityLabel={name} source={source} onError={() => setFailed(true)} resizeMode="contain" style={s.photo} />}
      <Soft>{[name, note].filter(Boolean).join(", ")}</Soft>
    </View>
  );
}
/** Photos from the camera or the gallery; with `staged`, each is from before or after the work. */
export function PhotoPick({ photos, onChange, staged, max = 10 }: { photos: StagedPhoto[]; onChange: (p: StagedPhoto[]) => void; staged?: boolean; max?: number }) {
  const [error, setError] = useState<string | null>(null);
  async function pick(live: boolean) {
    setError(null);
    const options: ImagePicker.ImagePickerOptions = { mediaTypes: "images", quality: 0.7, exif: true, allowsMultipleSelection: !live && max > 1, selectionLimit: max - photos.length };
    try {
      if (live && !(await ImagePicker.requestCameraPermissionsAsync()).granted) { setError("The camera is not allowed. Allow it in the phone's settings."); return; }
      const r = live ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
      if (!r.canceled) onChange([...photos, ...r.assets.map((a) => ({ uri: a.uri, stage: "after" as Stage }))].slice(0, max));
    } catch { setError("The photo could not be opened."); }
  }
  return (
    <View style={{ gap: 10 }}>
      <View style={s.wrap}>
        <Button kind="quiet" icon="camera-outline" label="Take a photo" disabled={photos.length >= max} onPress={() => void pick(true)} />
        <Button kind="quiet" icon="image-outline" label="Choose photos" disabled={photos.length >= max} onPress={() => void pick(false)} />
      </View>
      {error && <Notice text={error} />}
      {photos.map((p, i) => (
        <View key={`${p.uri}-${i}`} style={s.picked}>
          <Image source={{ uri: p.uri }} style={{ width: 72, height: 72, borderRadius: 10 }} />
          <View style={{ flex: 1 }}>
            {staged && <View style={s.wrap}>{(["before", "after"] as const).map((v) => <Chip key={v} label={v === "before" ? "Before" : "After"} on={p.stage === v} onPress={() => onChange(photos.map((x, j) => (j === i ? { ...x, stage: v } : x)))} />)}</View>}
            <LinkButton label="Remove" onPress={() => onChange(photos.filter((_, j) => j !== i))} />
          </View>
        </View>
      ))}
    </View>
  );
}

export const Chip = ({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) => (
  <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ selected: on }} onPress={onPress} style={[s.chip, on && { backgroundColor: color.road, borderColor: color.road }]}><T size={15} weight="semibold" tone={on ? color.white : color.roadDeep}>{label}</T></Pressable>
);
export const Row = ({ children }: { children: ReactNode }) => <View style={s.wrap}>{children}</View>;
export const Fact = ({ name, children }: { name: string; children: ReactNode }) => <View style={s.fact}><T size={14} tone={color.soft}>{name}</T><T weight="semibold">{children}</T></View>;
export const Section = ({ title, children }: { title: string; children: ReactNode }) => <Card><T accessibilityRole="header" weight="bold" size={20}>{title}</T>{children}</Card>;

export const s = StyleSheet.create({
  photo: { width: "100%", height: 230, borderRadius: 12, backgroundColor: color.roadTint },
  picked: { flexDirection: "row", gap: 12, alignItems: "center" },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8, alignItems: "center" },
  chip: { minHeight: 42, borderRadius: 10, borderWidth: 1, borderColor: "#b9c5be", backgroundColor: color.white, paddingHorizontal: 14, justifyContent: "center" },
  fact: { minWidth: "44%", flexGrow: 1, flexBasis: "44%" },
});

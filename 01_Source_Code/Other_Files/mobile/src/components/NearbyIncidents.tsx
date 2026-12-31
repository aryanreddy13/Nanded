import * as Location from "expo-location";
import { useEffect, useState } from "react";
import { AppState, View } from "react-native";
import type { NearIncident } from "../../../frontend/src/api/types";
import { ApiError, api } from "../lib/api";
import { useCitizen } from "../lib/citizen";
import { t, type Key, type Lang } from "../lib/i18n";
import { color } from "../lib/theme";
import { whereAmI } from "../lib/where";
import { People } from "./SameProblem";
import { Button, Notice, T } from "./ui";

/** Area incidents the supervisor announced, for people nearby. The position is used only if it was allowed before. */
export function NearbyIncidents({ lang }: { lang: Lang }) {
  const me = useCitizen();
  const [near, setNear] = useState<NearIncident[]>([]);
  const [joined, setJoined] = useState<Record<string, number | null>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Key | null>(null);
  useEffect(() => {
    let live = true;
    const look = async () => {
      const allowed = await Location.getForegroundPermissionsAsync().then((p) => Boolean(p?.granted), () => false);
      const spot = allowed ? await whereAmI() : null;
      const found = await api.areaNear({ language: lang, ...(spot ? { lat: spot.lat, lon: spot.lon } : {}) }).catch(() => []);
      if (live) setNear(found);
    };
    void look();
    const back = AppState.addEventListener("change", (v) => { if (v === "active") void look(); });
    return () => { live = false; back.remove(); };
  }, [lang]);

  async function join(id: string) {
    setBusy(true); setError(null);
    try { const r = await api.join(id, { phone: me?.phone || undefined, language: lang }); setJoined((all) => ({ ...all, [id]: r.people })); } catch (e) { setError(e instanceof ApiError ? "errState" : "errNetwork"); } finally { setBusy(false); }
  }
  if (!near.length) return null;
  return (
    <View style={{ gap: 12 }}>
      {near.map((n) => (
        <View key={n.area_id} style={{ backgroundColor: color.roadTint, borderRadius: 18, padding: 18, gap: 10 }}>
          <People n={joined[n.grievance_id] ?? n.people} lang={lang} />
          <T accessibilityRole="header" weight="bold" size={24}>{n.area_title}</T>
          <T>{[n.problem, n.place, n.department, n.status_text].filter(Boolean).join(", ")}</T>
          {n.grievance_id in joined ? <T weight="semibold">{t(lang, "smJoined")} {n.grievance_id}</T> : <Button label={t(lang, "smJoin")} disabled={busy} onPress={() => void join(n.grievance_id)} />}
        </View>
      ))}
      {error && <Notice text={t(lang, error)} />}
    </View>
  );
}

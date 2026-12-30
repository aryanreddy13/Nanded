import { useEffect, useMemo, useRef, useState } from "react";
import { Image, PanResponder, Platform, Pressable, StyleSheet, View } from "react-native";
import Svg, { Circle, Polygon } from "react-native-svg";
import { staff } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Notice, T } from "../ui";
import { Chip, Head, Row, Soft, openUrl, sentence, useLoad } from "./kit";

const TILE = 256, HEIGHT = 360;
const COLOR: Record<string, string> = { CRITICAL: "#c4281c", HIGH: "#e07400", MEDIUM: "#a07400", LOW: "#0a5c43" };
type LatLon = [number, number];
/** Where a place lies on the flat world map at one zoom, in pixels. */
export const flat = ([lat, lon]: LatLon, zoom: number) => {
  const size = TILE * 2 ** zoom, sin = Math.sin((lat * Math.PI) / 180);
  return { x: ((lon + 180) / 360) * size, y: (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * size };
};
const round = ({ x, y }: { x: number; y: number }, zoom: number): LatLon => {
  const size = TILE * 2 ** zoom;
  return [(Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / size))) * 180) / Math.PI, (x / size) * 360 - 180];
};
/** The closest look that still shows every place. */
export function fit(places: LatLon[], width: number): { center: LatLon; zoom: number } {
  if (!places.length) return { center: [19.16, 77.31], zoom: 9 };
  const lats = places.map((p) => p[0]), lons = places.map((p) => p[1]);
  const a: LatLon = [Math.max(...lats), Math.min(...lons)], b: LatLon = [Math.min(...lats), Math.max(...lons)];
  let zoom = 13;
  for (; zoom > 5; zoom--) { const p = flat(a, zoom), q = flat(b, zoom); if (q.x - p.x < width - 60 && q.y - p.y < HEIGHT - 60) break; }
  return { center: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], zoom };
}

/** The map of open cases on OpenStreetMap: centres of areas, never a citizen's exact place. */
export function CaseMap({ version }: { version: number }) {
  const [res, setRes] = useState(7);
  const { data, failed } = useLoad(() => staff.map(res), version * 10 + res);
  const [width, setWidth] = useState(0);
  const [view, setView] = useState<{ center: LatLon; zoom: number } | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [tiles, setTiles] = useState<"ok" | "failed">("ok");
  const open = useMemo(() => (data?.cells ?? []).filter((c) => c.open_count > 0), [data]);
  const secret = (data?.taluka_summary ?? []).filter((t) => t.sensitive_count > 0);
  const places = [...open.map((c) => c.center), ...secret.flatMap((t) => (t.center ? [t.center] : []))];
  const key = places.map(String).sort().join("|");
  // Move the view only when a place is new, so a refresh never undoes the officer's own zoom.
  useEffect(() => { if (width && data) setView(fit(places, width)); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [key, width, !data]);

  const now = useRef(view); now.current = view;
  const from = useRef<{ x: number; y: number } | null>(null);
  const drag = useRef(PanResponder.create({
    onMoveShouldSetPanResponder: (_, g) => Math.hypot(g.dx, g.dy) > 6, onPanResponderTerminationRequest: () => false,
    onPanResponderGrant: () => { from.current = now.current && flat(now.current.center, now.current.zoom); },
    onPanResponderMove: (_, g) => { const v = now.current; if (v && from.current) setView({ ...v, center: round({ x: from.current.x - g.dx, y: from.current.y - g.dy }, v.zoom) }); },
  })).current;

  const zoom = view?.zoom ?? 9, mid = flat(view?.center ?? [19.16, 77.31], zoom);
  const left = mid.x - width / 2, top = mid.y - HEIGHT / 2;
  const at = (p: LatLon) => { const q = flat(p, zoom); return { x: q.x - left, y: q.y - top }; };
  const grid: { x: number; y: number }[] = [];
  if (view && width) for (let x = Math.floor(left / TILE); x * TILE < left + width; x++) for (let y = Math.floor(top / TILE); y * TILE < top + HEIGHT; y++) if (y >= 0 && y < 2 ** zoom && x >= 0 && x < 2 ** zoom) grid.push({ x, y });
  const look = (by: number) => view && setView({ ...view, zoom: Math.min(17, Math.max(5, view.zoom + by)) });
  const chosen = open.find((c) => c.cell === picked);
  return (
    <>
      <Head title="Map of open cases" note="Centres of areas, never a citizen's exact position. Sensitive cases are counted by taluka only, as a ring at its centre." />
      <Row>{([[6, "Wide zones"], [7, "Localities"], [8, "Neighbourhoods"]] as const).map(([v, l]) => <Chip key={v} label={l} on={res === v} onPress={() => setRes(v)} />)}</Row>
      {failed && <Notice text="The map data could not be loaded. It is tried again every few seconds." />}
      {tiles === "failed" && <Notice text="The map pictures could not be loaded. Check the internet connection. The list below is complete." />}
      <View testID="map" style={m.map} onLayout={(e) => setWidth(e.nativeEvent.layout.width)} {...drag.panHandlers}>
        {grid.map(({ x, y }) => <Image key={`${zoom}/${x}/${y}`} source={{ uri: `https://tile.openstreetmap.org/${zoom}/${x}/${y}.png`, ...(Platform.OS === "web" ? {} : { headers: { "User-Agent": "NyayaSetuApp/1.0" } }) }} onError={() => setTiles("failed")} onLoad={() => setTiles("ok")}
          style={{ position: "absolute", left: x * TILE - left, top: y * TILE - top, width: TILE, height: TILE }} />)}
        {width > 0 && view && (
          <Svg width={width} height={HEIGHT} style={StyleSheet.absoluteFill} pointerEvents="none">
            {open.map((c) => <Polygon key={c.cell} points={c.boundary.map((p) => { const q = at(p); return `${q.x},${q.y}`; }).join(" ")} fill={COLOR[c.priority] ?? color.soft} fillOpacity={0.35} stroke={COLOR[c.priority] ?? color.soft} strokeWidth={2} />)}
            {secret.map((t) => t.center && <Circle key={t.taluka} cx={at(t.center).x} cy={at(t.center).y} r={9} fill="#ffffff" stroke={color.road} strokeWidth={3} />)}
            {open.map((c) => <Circle key={`dot-${c.cell}`} cx={at(c.center).x} cy={at(c.center).y} r={picked === c.cell ? 13 : 9} fill={COLOR[c.priority] ?? color.soft} stroke="#ffffff" strokeWidth={2} />)}
          </Svg>
        )}
        <View style={m.zoom}>{([["+", 1, "Closer"], ["−", -1, "Further away"]] as const).map(([sign, by, name]) => <Pressable key={name} accessibilityRole="button" accessibilityLabel={name} onPress={() => look(by)} style={m.sign}><T weight="bold" size={22}>{sign}</T></Pressable>)}</View>
        <Pressable accessibilityRole="link" onPress={() => openUrl("https://www.openstreetmap.org/copyright")} style={m.credit}><T size={11}>© OpenStreetMap contributors</T></Pressable>
      </View>
      {chosen && <Notice kind="info" text={`${chosen.taluka}: ${chosen.open_count} open of ${chosen.count}, ${sentence(chosen.priority)}, mostly ${chosen.top_category}`} />}
      {data && !open.length && !secret.length && <Notice kind="info" text="No open cases on the map yet. New complaints appear here automatically." />}
      {open.map((c) => (
        <Pressable key={c.cell} accessibilityRole="button" onPress={() => { setPicked(c.cell); setView({ center: c.center, zoom: 13 }); }} style={m.line}>
          <View style={{ width: 14, height: 14, borderRadius: 3, backgroundColor: COLOR[c.priority] ?? color.soft }} /><T style={{ flex: 1 }}>{c.taluka}: {c.open_count} open ({sentence(c.priority)})</T>
        </Pressable>
      ))}
      {secret.map((t) => <T key={t.taluka}>{t.taluka}: {t.sensitive_count} sensitive (taluka only)</T>)}
      {(data?.taluka_summary ?? []).filter((t) => !t.center && t.open_count > 0).map((t) => <Soft key={t.taluka}>{t.taluka}: {t.open_count} open (place not known, not on the map)</Soft>)}
    </>
  );
}

const m = StyleSheet.create({
  map: { height: HEIGHT, borderRadius: 16, overflow: "hidden", backgroundColor: color.roadTint },
  zoom: { position: "absolute", right: 10, top: 10, gap: 6 },
  sign: { width: 44, height: 44, borderRadius: 10, alignItems: "center", justifyContent: "center", backgroundColor: color.white },
  credit: { position: "absolute", right: 0, bottom: 0, backgroundColor: "#ffffffcc", paddingHorizontal: 6 },
  line: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 46, borderBottomWidth: 1, borderColor: color.line },
});

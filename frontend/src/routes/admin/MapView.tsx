import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { api, type HotspotsResponse } from "../../api/client";
import { Icon } from "../../components/Icon";
import { useLoad } from "../../utils/useLoad";
import { PageHead, sentence } from "./ui";

const REFRESH_MS = 15_000;

const PRIORITY_COLOR: Record<string, string> = {
  CRITICAL: "#c4281c",
  HIGH: "#e07400",
  MEDIUM: "#a07400",
  LOW: "#0a5c43",
};

export function MapView() {
  const mapEl = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const shown = useRef("");
  const { data, failed, reload } = useLoad<HotspotsResponse>(() => api.hotspots(7));

  // New cases appear while the map stays open.
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden) void reload(); }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [reload]);

  useEffect(() => {
    if (!mapEl.current || !data) return;
    if (!mapRef.current) {
      mapRef.current = L.map(mapEl.current).setView([19.16, 77.31], 10);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(mapRef.current);
    }
    const map = mapRef.current;
    const layer = L.layerGroup().addTo(map);
    const bounds: [number, number][] = [];

    for (const c of data.cells) {
      const color = PRIORITY_COLOR[c.priority] ?? "#475a52";
      const label = `${c.taluka}: ${c.open_count} open / ${c.count} total (${c.priority}), mostly ${c.top_category}`;
      L.polygon(c.boundary, { color, fillColor: color, fillOpacity: 0.4, weight: 2 })
        .bindPopup(label)
        .addTo(layer);
      // The area itself is too small to see on a map of the whole state, so a dot marks it.
      if (c.open_count) {
        L.circleMarker(c.center, { radius: 9, color: "#ffffff", fillColor: color, fillOpacity: 1, weight: 2 }).bindPopup(label).addTo(layer);
      }
      bounds.push(c.center);
    }
    for (const s of data.taluka_summary) {
      if (!s.center || !s.sensitive_count) continue;
      L.circleMarker(s.center, { radius: 9, color: "#0a5c43", fillColor: "#ffffff", fillOpacity: 0.9, weight: 3 })
        .bindPopup(`${s.taluka}: ${s.sensitive_count} sensitive (taluka-only)`)
        .addTo(layer);
      bounds.push(s.center);
    }
    // Move the view only when a place is new, so a refresh never undoes the officer's own zoom.
    const places = bounds.map(String).sort().join("|");
    if (bounds.length && places !== shown.current) map.fitBounds(bounds, { maxZoom: 13, padding: [20, 20] });
    shown.current = places;

    return () => {
      layer.remove();
    };
  }, [data]);

  return (
    <section>
      <PageHead title="Map of open cases" note="Shows the centre of each area, never a citizen's exact position. Sensitive cases are counted by taluka only, as a ring at its centre. Updates by itself.">
        <ul className="flex flex-wrap gap-x-5 gap-y-1">
          {Object.entries(PRIORITY_COLOR).map(([p, col]) => (
            <li key={p} className="flex items-center gap-2"><span className="size-3 rounded-sm" style={{ backgroundColor: col }} />{sentence(p)}</li>
          ))}
        </ul>
      </PageHead>
      {failed && <p role="alert" className="mb-4 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">The map data could not be loaded. It is tried again every few seconds.</p>}
      <div className="grid gap-6 xl:grid-cols-[1fr_19rem]">
        <div ref={mapEl} className="isolate h-[60vh] min-h-80 w-full overflow-hidden rounded-2xl bg-road-tint" data-testid="hotspot-map" />
        {data && (
          <ul className="max-h-[60vh] overflow-y-auto">
            {data.cells.filter((c) => c.open_count > 0).map((c) => (
              <li key={c.cell} className="flex items-center gap-2.5 border-b border-line py-2.5">
                <span className="size-3 shrink-0 rounded-sm" style={{ backgroundColor: PRIORITY_COLOR[c.priority] }} /><span>{c.taluka}: {c.open_count} open ({c.priority})</span>
              </li>
            ))}
            {data.taluka_summary.filter((t) => t.sensitive_count > 0).map((t) => (
              <li key={t.taluka} className="flex items-center gap-2 border-b border-line py-2.5">
                <span className="-ml-0.5 text-road"><Icon name="shield" size={18} /></span><span>{t.taluka}: {t.sensitive_count} sensitive (taluka-only)</span>
              </li>
            ))}
            {data.taluka_summary.filter((t) => !t.center && t.open_count > 0).map((t) => (
              <li key={`unplaced-${t.taluka}`} className="border-b border-line py-2.5 text-soft">{t.taluka}: {t.open_count} open (place not known, not on the map)</li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

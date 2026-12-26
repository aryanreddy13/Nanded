import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { api, type HotspotsResponse } from "../../api/client";
import { Icon } from "../../components/Icon";
import { useLoad } from "../../utils/useLoad";
import { PageHead, sentence } from "./ui";

const REFRESH_MS = 5_000;

const PRIORITY_COLOR: Record<string, string> = {
  CRITICAL: "#c4281c",
  HIGH: "#e07400",
  MEDIUM: "#a07400",
  LOW: "#0a5c43",
};

export function MapView() {
  const mapEl = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const markerByCell = useRef<Map<string, L.Layer>>(new Map());
  const shown = useRef("");
  const [res, setRes] = useState(7);
  const [tileErr, setTileErr] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const { data, failed, reload } = useLoad<HotspotsResponse>(() => api.hotspots(res), res);

  // Keep the OpenStreetMap hotspots live while the tab is open or refocused.
  useEffect(() => {
    const refreshIfVisible = () => { if (!document.hidden) void reload(); };
    const timer = setInterval(refreshIfVisible, REFRESH_MS);
    document.addEventListener("visibilitychange", refreshIfVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refreshIfVisible);
    };
  }, [reload]);

  // Initialize Leaflet + live OpenStreetMap tile layer once on mount and clean up on unmount.
  useEffect(() => {
    if (!mapEl.current || mapRef.current) return;
    const map = L.map(mapEl.current).setView([19.16, 77.31], 10);
    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    });
    tiles.on?.("tileload", () => setTileErr(false));
    tiles.on?.("tileerror", () => setTileErr(true));
    tiles.addTo(map);
    mapRef.current = map;
    const raf = requestAnimationFrame(() => map.invalidateSize?.());
    return () => {
      cancelAnimationFrame(raf);
      layerRef.current?.remove?.();
      layerRef.current = null;
      map.remove?.();
      mapRef.current = null;
      shown.current = "";
    };
  }, []);

  useEffect(() => {
    if (data) setUpdatedAt(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }));
  }, [data]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !data) return;
    layerRef.current?.remove?.();
    const layer = L.layerGroup().addTo(map);
    layerRef.current = layer;
    markerByCell.current.clear();
    const bounds: [number, number][] = [];

    for (const c of data.cells) {
      const color = PRIORITY_COLOR[c.priority] ?? "#475a52";
      const label = `${c.taluka}: ${c.open_count} open / ${c.count} total (${c.priority}), mostly ${c.top_category}`;
      const poly = L.polygon(c.boundary, { color, fillColor: color, fillOpacity: 0.4, weight: 2 })
        .bindPopup(label)
        .addTo(layer);
      markerByCell.current.set(c.cell, poly);
      // The area itself is too small to see on a map of the whole state, so a dot marks it.
      if (c.open_count) {
        const dot = L.circleMarker(c.center, { radius: 9, color: "#ffffff", fillColor: color, fillOpacity: 1, weight: 2 })
          .bindPopup(label)
          .addTo(layer);
        markerByCell.current.set(c.cell, dot);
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

  function focusCell(cell: string, center: [number, number]) {
    const map = mapRef.current;
    if (!map) return;
    if (typeof map.flyTo === "function") map.flyTo(center, 13, { duration: 0.5 });
    else map.setView(center, 13);
    const target = markerByCell.current.get(cell) as { openPopup?: () => void } | undefined;
    target?.openPopup?.();
  }

  return (
    <section>
      <PageHead title="Map of open cases" note="Live OpenStreetMap view of area centres (never a citizen's exact position). Sensitive cases are counted by taluka only, as a ring at its centre.">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <ul className="flex flex-wrap gap-x-5 gap-y-1">
            {Object.entries(PRIORITY_COLOR).map(([p, col]) => (
              <li key={p} className="flex items-center gap-2"><span className="size-3 rounded-sm" style={{ backgroundColor: col }} />{sentence(p)}</li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-road-tint px-2.5 py-1 font-semibold text-road">
              <span className="size-2 rounded-full bg-road animate-pulse" aria-hidden="true" />
              Live{updatedAt ? ` · ${updatedAt}` : ""}
            </span>
            <select aria-label="Area size" className="field-sm rounded-lg border border-line bg-white px-2.5" value={res} onChange={(e) => setRes(Number(e.target.value))}>
              <option value={6}>Wide zones (H3 6)</option>
              <option value={7}>Localities (H3 7)</option>
              <option value={8}>Neighbourhoods (H3 8)</option>
            </select>
            <button type="button" onClick={() => void reload()} className="btn btn-quiet btn-sm">Refresh</button>
          </div>
        </div>
      </PageHead>
      {failed && <p role="alert" className="mb-4 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">The map data could not be loaded. It is tried again every few seconds.</p>}
      {tileErr && <p role="status" className="mb-4 rounded-xl bg-marigold-tint p-4 font-medium">OpenStreetMap tiles could not load from tile.openstreetmap.org. Check internet access or reload.</p>}
      <div className="grid gap-6 xl:grid-cols-[1fr_19rem]">
        <div ref={mapEl} className="isolate h-[60vh] min-h-80 w-full overflow-hidden rounded-2xl bg-road-tint" data-testid="hotspot-map" />
        {data && (
          <ul className="max-h-[60vh] overflow-y-auto">
            {data.cells.filter((c) => c.open_count > 0).length === 0 && data.taluka_summary.filter((t) => t.sensitive_count > 0 || (!t.center && t.open_count > 0)).length === 0 && (
              <li className="rounded-xl bg-road-tint p-4 text-soft">No open cases on the map yet. New complaints appear here automatically.</li>
            )}
            {data.cells.filter((c) => c.open_count > 0).map((c) => (
              <li key={c.cell} className="border-b border-line">
                <button type="button" onClick={() => focusCell(c.cell, c.center)} className="flex w-full items-center gap-2.5 py-2.5 text-left hover:bg-road-tint/60 rounded-lg px-1.5">
                  <span className="size-3 shrink-0 rounded-sm" style={{ backgroundColor: PRIORITY_COLOR[c.priority] }} />
                  <span>{c.taluka}: {c.open_count} open ({c.priority})</span>
                </button>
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

import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { api, type HotspotsResponse } from "../../api/client";
import { TimeLapse } from "./TimeLapse";

const PRIORITY_COLOR: Record<string, string> = {
  CRITICAL: "#dc2626",
  HIGH: "#ea580c",
  MEDIUM: "#ca8a04",
  LOW: "#16a34a",
};

export function MapView() {
  const mapEl = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const [data, setData] = useState<HotspotsResponse | null>(null);

  useEffect(() => {
    api.hotspots(7).then(setData).catch(() => {});
  }, []);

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
      const color = PRIORITY_COLOR[c.priority] ?? "#2563eb";
      L.polygon(c.boundary, { color, fillColor: color, fillOpacity: 0.4, weight: 2 })
        .bindPopup(`${c.taluka}: ${c.open_count} open / ${c.count} total (${c.priority}) — ${c.top_category}`)
        .addTo(layer);
      bounds.push(c.center);
    }
    if (bounds.length) map.fitBounds(bounds, { maxZoom: 13, padding: [20, 20] });

    return () => {
      layer.remove();
    };
  }, [data]);

  return (
    <div className="rounded border bg-white p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">GIS Hotspot Map</h2>
        <div className="flex gap-2 text-xs">
          {Object.entries(PRIORITY_COLOR).map(([p, col]) => (
            <span key={p} className="inline-flex items-center gap-1">
              <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: col }} />
              {p}
            </span>
          ))}
        </div>
      </div>
      <p className="mb-2 text-xs text-slate-500">
        Centroids only (no exact citizen GPS). Sensitive cases are aggregated at taluka level.
      </p>
      <div ref={mapEl} className="h-80 w-full rounded border" data-testid="hotspot-map" />
      {data && (
        <div className="mt-2 flex flex-wrap gap-2 text-xs">
          {data.cells.map((c) => (
            <span key={c.cell} className="rounded border px-2 py-0.5">
              {c.taluka}: {c.open_count} open ({c.priority})
            </span>
          ))}
          {data.taluka_summary.filter((t) => t.sensitive_count > 0).map((t) => (
            <span key={t.taluka} className="rounded border border-amber-300 bg-amber-50 px-2 py-0.5">
              {t.taluka}: {t.sensitive_count} sensitive (taluka-only)
            </span>
          ))}
        </div>
      )}
      <div className="mt-3">
        <TimeLapse />
      </div>
    </div>
  );
}

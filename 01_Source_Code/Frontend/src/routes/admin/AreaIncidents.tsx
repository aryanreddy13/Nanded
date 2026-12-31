import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { ApiError, api, type AreaIncident, type AreaPlace } from "../../api/client";
import { People } from "../../components/SameProblem";
import { useLoad } from "../../utils/useLoad";
import { CaseLink, statusName } from "./ui";

const km = (m: number) => (m < 1000 ? `${m} m` : `${(m / 1000).toLocaleString("en-IN", { maximumFractionDigits: 1 })} km`);

/** The part of the map where people see the banner. The centre is a map cell, never a citizen's position. */
function Circle({ centre, radius }: { centre: { lat: number; lon: number }; radius: number }) {
  const el = useRef<HTMLDivElement | null>(null);
  const circle = useRef<L.Circle | null>(null);
  const map = useRef<L.Map | null>(null);
  useEffect(() => {
    if (!el.current) return;
    const m = L.map(el.current, { scrollWheelZoom: false }).setView([centre.lat, centre.lon], 13);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "&copy; OpenStreetMap contributors", maxZoom: 19 }).addTo(m);
    circle.current = L.circle([centre.lat, centre.lon], { radius: 1, color: "#063b2c", fillOpacity: 0.15 }).addTo(m);
    map.current = m;
    return () => { m.remove(); map.current = null; circle.current = null; };
  }, [centre.lat, centre.lon]);
  useEffect(() => {
    if (!circle.current || !map.current) return;
    circle.current.setRadius(radius);
    map.current.fitBounds(circle.current.getBounds(), { padding: [16, 16] });
  }, [radius, centre.lat, centre.lon]);
  return <div ref={el} role="img" aria-label={`Map: everything within ${km(radius)} of the case`} className="mt-3 h-64 rounded-xl" />;
}

/** The supervisor names the incident and says how far it reaches. Nobody else can, and nothing starts it by itself. */
export function AreaForm({ id, title: named = "", radius: size, onDone }: { id: string; title?: string; radius?: number; onDone: () => void }) {
  const [at, setAt] = useState<AreaPlace | null>(null);
  const [title, setTitle] = useState(named);
  const [radius, setRadius] = useState(size ?? 1000);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    api.areaOf(id).then((a) => { if (live) { setAt(a); if (!size) setRadius(Math.max(100, Math.min(a.max_radius_m, a.radius_m))); } }, () => { if (live) setError("The place could not be loaded."); });
    return () => { live = false; };
  }, [id, size]);
  async function save() {
    setBusy(true); setError(null);
    try { await api.startArea({ grievance_id: id, title: title.trim(), radius_m: radius }); onDone(); } catch (e) {
      setError(e instanceof ApiError ? e.message : "The server could not be reached. Try again.");
    } finally { setBusy(false); }
  }
  return (
    <form className="mt-4 rounded-2xl bg-ground p-5" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <label className="block font-medium">Title people will read
        <input className="field mt-1" required minLength={3} maxLength={100} placeholder="Flood in Loha" value={title} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <label className="mt-4 block font-medium">Reaches {km(radius)} around the case
        <input type="range" className="mt-2 block w-full accent-road" min={100} max={at?.max_radius_m ?? 30_000} step={100} value={radius} onChange={(e) => setRadius(Number(e.target.value))} />
      </label>
      {at?.centre && <Circle centre={at.centre} radius={radius} />}
      <p className="mt-3 text-xs text-soft">People inside see a banner on the home page with a button to join this case.</p>
      {error && <p role="alert" className="mt-3 font-medium text-red-600">{error}</p>}
      <button type="submit" disabled={busy || title.trim().length < 3} className="btn btn-primary mt-4">{named ? "Save" : "Start the area incident"}</button>
    </form>
  );
}

/** Running area incidents. Everyone in the office sees them; only the supervisor changes or ends one. */
export function AreaIncidents({ onOpen, supervisor }: { onOpen?: (id: string) => void; supervisor: boolean }) {
  const { data, reload } = useLoad<AreaIncident[]>(() => api.areaIncidents());
  const [edit, setEdit] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function end(id: number) {
    setError(null);
    try { await api.endArea(id); await reload(); } catch (e) { setError(e instanceof ApiError ? e.message : "The server could not be reached. Try again."); }
  }
  if (!data?.length) return null;
  return (
    <section className="mb-8">
      <h3 className="mb-3 text-base font-bold">Running area incidents</h3>
      {error && <p role="alert" className="mb-3 font-medium text-red-600">{error}</p>}
      <ul className="space-y-3">
        {data.map((a) => (
          <li key={a.id} className="sheet p-5 md:p-6">
            <People n={a.people} lang="en" />
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <strong className="text-[1.375rem] leading-tight font-bold">{a.title}</strong>
                <p className="text-soft"><CaseLink id={a.grievance_id} onOpen={onOpen} /> {[a.problem, a.place, a.department, statusName(a.status), `within ${km(a.radius_m)}`].filter(Boolean).join(", ")}</p>
              </div>
              {supervisor && (
                <div className="flex gap-2">
                  <button type="button" className="btn btn-quiet btn-sm" aria-expanded={edit === a.id} onClick={() => setEdit(edit === a.id ? null : a.id)}>Change title or area</button>
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => void end(a.id)}>End</button>
                </div>
              )}
            </div>
            {edit === a.id && <AreaForm id={a.grievance_id} title={a.title} radius={a.radius_m} onDone={() => { setEdit(null); void reload(); }} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

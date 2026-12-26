import type { Spot } from "../api/client";

/** The phone's position, or null when it is refused, switched off or takes too long. */
export const whereAmI = (fresh = false): Promise<Spot | null> => new Promise((done) => {
  if (!navigator.geolocation) { done(null); return; }
  navigator.geolocation.getCurrentPosition(
    ({ coords: c }) => done({ lat: c.latitude, lon: c.longitude, accuracy_m: c.accuracy }),
    () => done(null), { enableHighAccuracy: true, timeout: 15_000, maximumAge: fresh ? 0 : 60_000 });
});

/** Whether the citizen already allowed it, so that asking shows no question. */
export async function mayLocate(): Promise<boolean> {
  try { return (await navigator.permissions.query({ name: "geolocation" })).state === "granted"; } catch { return false; }
}

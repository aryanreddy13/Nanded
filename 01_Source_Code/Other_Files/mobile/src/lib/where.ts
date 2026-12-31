import * as Location from "expo-location";
import type { Spot } from "./api";

const WAIT_MS = 15_000;

/** The phone's position, or null when it is refused, switched off or takes too long. */
export async function whereAmI(fresh = false): Promise<Spot | null> {
  try {
    if (!(await Location.requestForegroundPermissionsAsync()).granted) return null;
    const recent = fresh ? null : await Location.getLastKnownPositionAsync({ maxAge: 60_000, requiredAccuracy: 200 });
    const at = recent ?? await Promise.race([
      Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High }),
      new Promise<null>((done) => setTimeout(() => done(null), WAIT_MS)),
    ]);
    return at && { lat: at.coords.latitude, lon: at.coords.longitude, accuracy_m: at.coords.accuracy ?? undefined };
  } catch { return null; }
}

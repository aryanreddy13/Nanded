import AsyncStorage from "@react-native-async-storage/async-storage";
import { useSyncExternalStore } from "react";

/** The citizen who proved their phone number, for as long as the server's login lasts (8 hours). */
export interface Citizen { token: string; expires_at: number; phone: string }

const KEY = "nyaya.citizen";
const alive = (c: Citizen | null) => (c?.phone && c.expires_at * 1000 > Date.now() ? c : null);
let who: Citizen | null = null;
const watchers = new Set<() => void>();
function become(next: Citizen | null) {
  who = next;
  (next ? AsyncStorage.setItem(KEY, JSON.stringify(next)) : AsyncStorage.removeItem(KEY)).catch(() => {});
  watchers.forEach((fn) => fn());
}
export const citizen = {
  get: () => alive(who),
  set: (c: Citizen) => become(c),
  clear: () => become(null),
  /** Called once when the app opens. */
  load: async () => {
    try { who = alive(JSON.parse((await AsyncStorage.getItem(KEY)) ?? "null") as Citizen | null); } catch { who = null; }
    watchers.forEach((fn) => fn());
  },
  subscribe: (fn: () => void) => { watchers.add(fn); return () => { watchers.delete(fn); }; },
};
export const useCitizen = () => useSyncExternalStore(citizen.subscribe, citizen.get, citizen.get);

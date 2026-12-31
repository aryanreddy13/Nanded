import AsyncStorage from "@react-native-async-storage/async-storage";
import { useSyncExternalStore } from "react";

export interface OfficerSession {
  token: string;
  officer_id: string;
  name: string;
  department_id: string;
  level: number;
}

const KEY = "nyaya.officer";
let current: OfficerSession | null = null;
const watchers = new Set<() => void>();

/** Read `exp` from the server's `<base64json>.<hmac>` token without trusting it for authz. */
function tokenExpiryMs(token: string): number | null {
  try {
    const part = token.split(".")[0];
    if (!part) return null;
    const b64 = part.replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const decoded = typeof atob === "function" ? atob(padded) : Buffer.from(padded, "base64").toString("utf8");
    const parsed = JSON.parse(decoded) as { exp?: number };
    return typeof parsed.exp === "number" ? parsed.exp * 1000 : null;
  } catch {
    return null;
  }
}

function alive(s: OfficerSession | null): OfficerSession | null {
  if (!s || !s.token) return null;
  const exp = tokenExpiryMs(s.token);
  if (exp !== null && exp <= Date.now()) return null;
  return s;
}

function become(next: OfficerSession | null) {
  current = next;
  (next ? AsyncStorage.setItem(KEY, JSON.stringify(next)) : AsyncStorage.removeItem(KEY)).catch(() => {});
  watchers.forEach((fn) => fn());
}

export const officer = {
  get: () => alive(current),
  set: (s: OfficerSession) => become(s),
  clear: () => become(null),
  load: async () => {
    try {
      const parsed = JSON.parse((await AsyncStorage.getItem(KEY)) ?? "null") as OfficerSession | null;
      current = alive(parsed);
      if (parsed && !current) AsyncStorage.removeItem(KEY).catch(() => {});
    } catch {
      current = null;
    }
    watchers.forEach((fn) => fn());
  },
  subscribe: (fn: () => void) => {
    watchers.add(fn);
    return () => {
      watchers.delete(fn);
    };
  },
};

export const useOfficer = () => useSyncExternalStore(officer.subscribe, officer.get, officer.get);

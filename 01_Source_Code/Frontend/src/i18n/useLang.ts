import { useSyncExternalStore } from "react";
import type { Lang } from "../api/client";

const KEY = "nyaya.lang";
const listeners = new Set<() => void>();
let memory: Lang = "en"; // used when storage is blocked

function saved(): Lang {
  try {
    const v = sessionStorage.getItem(KEY);
    return v === "mr" || v === "hi" ? v : "en";
  } catch { return memory; }
}

function pick(l: Lang) {
  memory = l;
  try { sessionStorage.setItem(KEY, l); } catch { /* storage blocked: kept until the page reloads */ }
  listeners.forEach((fn) => fn());
}

const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };

/** The citizen's language, shared by the menu and every citizen page for as long as the tab is open. */
export function useLang(): [Lang, (l: Lang) => void] {
  return [useSyncExternalStore(subscribe, saved), pick];
}

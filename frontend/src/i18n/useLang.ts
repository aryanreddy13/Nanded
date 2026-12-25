import { useState } from "react";
import type { Lang } from "../api/client";

const KEY = "nyaya.lang";

function saved(): Lang {
  try {
    const v = sessionStorage.getItem(KEY);
    return v === "mr" || v === "hi" ? v : "en";
  } catch { return "en"; }
}

/** The citizen's language, shared by the citizen pages for as long as the tab is open. */
export function useLang(): [Lang, (l: Lang) => void] {
  const [lang, setLang] = useState<Lang>(saved);
  return [lang, (l) => {
    setLang(l);
    try { sessionStorage.setItem(KEY, l); } catch { /* storage blocked: kept until the page changes */ }
  }];
}

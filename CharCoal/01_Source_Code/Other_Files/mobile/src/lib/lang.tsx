import AsyncStorage from "@react-native-async-storage/async-storage";
import { createContext, use, useEffect, useState, type ReactNode } from "react";
import type { Lang } from "./i18n";

const KEY = "nyaya.lang";
const Context = createContext<[Lang, (l: Lang) => void]>(["mr", () => {}]);

/** The citizen's language for every screen, remembered on this phone. */
export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>("mr");
  useEffect(() => {
    AsyncStorage.getItem(KEY).then((v) => { if (v === "mr" || v === "hi" || v === "en") setLang(v); }).catch(() => {});
  }, []);
  const pick = (l: Lang) => { setLang(l); AsyncStorage.setItem(KEY, l).catch(() => {}); };
  return <Context value={[lang, pick]}>{children}</Context>;
}

export const useLang = () => use(Context);

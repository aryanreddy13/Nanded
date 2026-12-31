import en from "./en.json";
import hi from "./hi.json";
import mr from "./mr.json";
import type { Lang } from "../api/client";

const dict = { en, hi, mr } as const;
export type Key = keyof typeof en;
export const LANG_LABELS: Record<Lang, string> = { mr: "मराठी", hi: "हिंदी", en: "English" };
export const t = (lang: Lang, key: Key): string => dict[lang][key] ?? en[key];

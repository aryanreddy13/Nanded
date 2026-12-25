import en from "../../../frontend/src/i18n/en.json";
import hi from "../../../frontend/src/i18n/hi.json";
import mr from "../../../frontend/src/i18n/mr.json";

export type Lang = "mr" | "hi" | "en";
export type Key = keyof typeof en;
const dict: Record<Lang, Record<string, string>> = { en, hi, mr };
export const LANGS: [Lang, string][] = [["mr", "मराठी"], ["hi", "हिंदी"], ["en", "English"]];
export const t = (lang: Lang, key: Key): string => dict[lang][key] ?? en[key];
/** For names the server sends, such as a status; the name itself when there is no text for it. */
export const named = (lang: Lang, key: string, fallback: string): string => dict[lang][key] ?? (en as Record<string, string>)[key] ?? fallback;

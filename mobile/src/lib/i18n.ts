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

const mobileOnly = {
  en: {
    voiceAgentTitle: "Talk to Seva Sathi",
    voiceAgentSub: "Register or track your complaint by speaking.",
    callSarvamRetry: "Try Again",
    callNote: "Uses your phone's secure browser for real-time microphone audio. All API keys stay on the server.",
  },
  hi: {
    voiceAgentTitle: "सेवा साथी से बात करें",
    voiceAgentSub: "बोलकर शिकायत दर्ज करें या उसकी स्थिति जानें।",
    callSarvamRetry: "फिर से कोशिश करें",
    callNote: "माइक्रोफ़ोन ऑडियो के लिए फ़ोन का सुरक्षित ब्राउज़र खुलता है। सभी API कुंजियाँ सर्वर पर सुरक्षित रहती हैं।",
  },
  mr: {
    voiceAgentTitle: "सेवा साथीशी बोला",
    voiceAgentSub: "बोलून तक्रार नोंदवा किंवा तिची स्थिती जाणून घ्या.",
    callSarvamRetry: "पुन्हा प्रयत्न करा",
    callNote: "मायक्रोफोन ऑडिओसाठी फोनचा सुरक्षित ब्राउझर उघडतो. सर्व API की सर्व्हरवर सुरक्षित राहतात.",
  },
} as const;

export type MobileKey = keyof typeof mobileOnly.en;
export const tm = (lang: Lang, key: MobileKey): string => mobileOnly[lang][key] ?? mobileOnly.en[key];

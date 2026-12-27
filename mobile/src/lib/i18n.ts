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
    voiceAgentBtn: "Start Voice Call",
    voiceAgentBadge: "AI Voice Assistant",
    callSarvamTitle: "Talk to Seva Sathi",
    callSarvamSub: "Register or track your complaint by speaking in Hindi, Marathi or English. No phone number required.",
    callSarvamBtn: "Start Voice Call",
    callSarvamConnecting: "Connecting…",
    callSarvamOpened: "Secure voice call opened in your browser. End the call there when finished.",
    callSarvamErr: "Could not start the voice call right now. Check your internet connection and try again.",
    callSarvamRetry: "Try Again",
    callBackRegister: "Return to Register",
    callTrack: "Track Complaint",
    callUseFallback: "Use simulated call (fallback)",
    callHideFallback: "Hide simulated call",
    callNote: "Uses your phone's secure browser for real-time microphone audio. All API keys stay on the server.",
  },
  hi: {
    voiceAgentTitle: "सेवा साथी से बात करें",
    voiceAgentSub: "बोलकर शिकायत दर्ज करें या उसकी स्थिति जानें।",
    voiceAgentBtn: "कॉल शुरू करें",
    voiceAgentBadge: "AI वॉइस सहायक",
    callSarvamTitle: "सेवा साथी से बात करें",
    callSarvamSub: "हिंदी, मराठी या अंग्रेज़ी में बोलकर शिकायत दर्ज करें या स्थिति जानें। फ़ोन नंबर की ज़रूरत नहीं।",
    callSarvamBtn: "कॉल शुरू करें",
    callSarvamConnecting: "कनेक्ट हो रहा है…",
    callSarvamOpened: "सुरक्षित वॉइस कॉल आपके ब्राउज़र में खुल गया है। समाप्त होने पर वहीं कॉल बंद करें।",
    callSarvamErr: "अभी वॉइस कॉल शुरू नहीं हो सका। इंटरनेट कनेक्शन जाँचें और फिर से कोशिश करें।",
    callSarvamRetry: "फिर से कोशिश करें",
    callBackRegister: "शिकायत पृष्ठ पर लौटें",
    callTrack: "शिकायत की स्थिति देखें",
    callUseFallback: "सिम्युलेटेड कॉल उपयोग करें (फ़ॉलबैक)",
    callHideFallback: "सिम्युलेटेड कॉल छिपाएँ",
    callNote: "माइक्रोफ़ोन ऑडियो के लिए फ़ोन का सुरक्षित ब्राउज़र खुलता है। सभी API कुंजियाँ सर्वर पर सुरक्षित रहती हैं।",
  },
  mr: {
    voiceAgentTitle: "सेवा साथीशी बोला",
    voiceAgentSub: "बोलून तक्रार नोंदवा किंवा तिची स्थिती जाणून घ्या.",
    voiceAgentBtn: "कॉल सुरू करा",
    voiceAgentBadge: "AI व्हॉइस सहाय्यक",
    callSarvamTitle: "सेवा साथीशी बोला",
    callSarvamSub: "मराठी, हिंदी किंवा इंग्रजीत बोलून तक्रार नोंदवा किंवा स्थिती जाणून घ्या. फोन नंबरची गरज नाही.",
    callSarvamBtn: "कॉल सुरू करा",
    callSarvamConnecting: "जोडले जात आहे…",
    callSarvamOpened: "सुरक्षित व्हॉइस कॉल तुमच्या ब्राउझरमध्ये उघडला आहे. संपल्यावर तिथे कॉल बंद करा.",
    callSarvamErr: "आता व्हॉइस कॉल सुरू करता आला नाही. इंटरनेट तपासा आणि पुन्हा प्रयत्न करा.",
    callSarvamRetry: "पुन्हा प्रयत्न करा",
    callBackRegister: "नोंदणी पानावर परत जा",
    callTrack: "तक्रारीची स्थिती पहा",
    callUseFallback: "सिम्युलेटेड कॉल वापरा (फॉलबॅक)",
    callHideFallback: "सिम्युलेटेड कॉल लपवा",
    callNote: "मायक्रोफोन ऑडिओसाठी फोनचा सुरक्षित ब्राउझर उघडतो. सर्व API की सर्व्हरवर सुरक्षित राहतात.",
  },
} as const;

export type MobileKey = keyof typeof mobileOnly.en;
export const tm = (lang: Lang, key: MobileKey): string => mobileOnly[lang][key] ?? mobileOnly.en[key];

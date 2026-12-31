/** Call Back, the same on the website and in the app: what the server's answers mean on the screen. A state of the call
 *  itself is shown only when Sarvam has reported it; nothing here is guessed from the time that passes. */
export const HELPLINE = "+918064278961";
export const HELPLINE_SHOWN = "+91 80642 78961";
/** The chat that every WhatsApp button opens, with a first word ready to send. */
export const WHATSAPP_URL = "https://wa.me/918421861799?text=hi";

export interface CallbackState { state: string; attempt_id?: string | null; retry_after_s?: number }
export interface CallbackInfo { enabled: boolean; whatsapp: string | null }

const TEXTS = {
  requested: "cbRequested", connected: "cbConnected", completed: "cbCompleted", no_answer: "cbNoAnswer", busy: "cbBusy", failed: "cbFailed",
  requesting: "cbUncertain", uncertain: "cbUncertain", refused: "cbRefused", unreachable: "cbRefused",
  off: "cbOff", store: "cbOff", not_yours: "cbNotYours", login: "cbLogin", active: "cbActive", cooldown: "cbCooldown", limit: "cbLimit",
} as const;
export type CallbackText = (typeof TEXTS)[keyof typeof TEXTS] | "errPhone";
export interface CallbackView { text: CallbackText; bad: boolean; /** Until when no other call can be asked for. */ until: number; /** Sarvam may still have news. */ open: boolean }

const GOOD = ["requested", "connected", "completed", "active"];
export function callbackView({ state, retry_after_s = 0 }: CallbackState, now = Date.now()): CallbackView | null {
  const text = TEXTS[state as keyof typeof TEXTS];
  return text ? { text, bad: !GOOD.includes(state), until: now + retry_after_s * 1000, open: ["requested", "connected", "active"].includes(state) } : null;
}

/** For a request that failed. Without an answer from our own server the call may have been placed all the same. */
export function callbackError(status: number | null, detail: unknown, now = Date.now()): CallbackView {
  if (status === 422) return { text: "errPhone", bad: true, until: 0, open: false };
  const d = (detail ?? {}) as { reason?: string; retry_after_s?: number };
  return callbackView({ state: d.reason ?? "uncertain", retry_after_s: d.retry_after_s ?? (status === null ? 60 : 0) }, now)
    ?? { text: "cbUncertain", bad: true, until: now + 60_000, open: false };
}

export const mobileNumber = (typed: string): boolean =>
  /^[6-9]\d{9}$/.test(typed.replace(/[०-९]/g, (d) => String(d.charCodeAt(0) - 0x966)).replace(/\D/g, ""));

export const clock = (ms: number): string => { const s = Math.ceil(ms / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { api, type Help, type Lang, type SosType, type Spot } from "../api/client";
import { t, type Key } from "../i18n";
import { whereAmI } from "../utils/whereAmI";
import { CameraDialog, hasPageCamera } from "./CameraDialog";
import { Icon } from "./Icon";

const HOLD_MS = 2_000;
const COUNTDOWN_S = 10;
const SOS_TYPES: SosType[] = ["Fire", "Injury", "Attack", "Electric", "Other"];

type Phase = "idle" | "holding" | "countdown" | "sending" | "sent" | "failed" | "aborted" | "cancelled";

/** One-tap SOS: 108/112 visible from second 0; press-and-hold 2 s -> 10 s countdown -> send without draft_id. */
export function SosPanel({ lang, sessionId, spot = null }: { lang: Lang; sessionId: string; spot?: Spot | null }) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [holdPct, setHoldPct] = useState(0);
  const [secondsLeft, setSecondsLeft] = useState(COUNTDOWN_S);
  const [help, setHelp] = useState<Help | null>(null);
  const [sosType, setSosType] = useState<SosType | "">("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraDenied, setCameraDenied] = useState(false);
  const [updateMsg, setUpdateMsg] = useState<Key | null>(null);
  const [busy, setBusy] = useState(false);

  const holdTimer = useRef<number | null>(null);
  const holdTick = useRef<number | null>(null);
  const countTimer = useRef<number | null>(null);
  const cameraRef = useRef<HTMLInputElement | null>(null);
  const phaseRef = useRef<Phase>(phase);
  phaseRef.current = phase;

  function clearHold() {
    if (holdTimer.current !== null) { clearTimeout(holdTimer.current); holdTimer.current = null; }
    if (holdTick.current !== null) { clearInterval(holdTick.current); holdTick.current = null; }
    setHoldPct(0);
  }

  function clearCountdown() {
    if (countTimer.current !== null) { clearInterval(countTimer.current); countTimer.current = null; }
  }

  async function fireSos() {
    clearCountdown();
    setPhase("sending");
    try {
      const at = spot ?? await whereAmI(true);
      const res = await api.sosSend({ session_id: sessionId, language: lang, ...(at ?? {}) });
      setHelp(res);
      setPhase(res.state === "sent" ? "sent" : "failed");
    } catch {
      setHelp({ state: "failed", sent_to: [], has_location: false });
      setPhase("failed");
    }
  }

  function startHold() {
    if (phase === "countdown" || phase === "sending") return;
    clearHold();
    setPhase("holding");
    const started = Date.now();
    holdTick.current = window.setInterval(() => {
      setHoldPct(Math.min(100, Math.round(((Date.now() - started) / HOLD_MS) * 100)));
    }, 50);
    holdTimer.current = window.setTimeout(() => {
      clearHold();
      setSecondsLeft(COUNTDOWN_S);
      setPhase("countdown");
    }, HOLD_MS);
  }

  function cancelHold() {
    if (phaseRef.current !== "holding") return;
    clearHold();
    setPhase("idle");
  }

  // Run 10 s countdown when in countdown phase.
  useEffect(() => {
    if (phase !== "countdown") return;
    clearCountdown();
    countTimer.current = window.setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          clearCountdown();
          void fireSos();
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearCountdown();
  }, [phase]);

  // Stop countdown if the tab closes or hides: alert is not sent yet.
  useEffect(() => {
    const abortIfCounting = () => {
      if (phaseRef.current !== "countdown") return;
      clearCountdown();
      setPhase("aborted");
    };
    const onVis = () => { if (document.visibilityState === "hidden") abortIfCounting(); };
    window.addEventListener("pagehide", abortIfCounting);
    document.addEventListener("visibilitychange", onVis);
    return () => {
      window.removeEventListener("pagehide", abortIfCounting);
      document.removeEventListener("visibilitychange", onVis);
      clearHold();
      clearCountdown();
    };
  }, []);

  async function sendDetails() {
    setBusy(true); setUpdateMsg(null);
    try {
      const at = spot ?? await whereAmI(true);
      const res = await api.sosUpdate({
        session_id: sessionId,
        language: lang,
        alert_id: help?.alert_id,
        sos_type: sosType,
        name: name.trim(),
        phone: phone.trim(),
        photo: photo ?? undefined,
        ...(at ?? {}),
      });
      setHelp((prev) => ({ ...res, alert_id: res.alert_id ?? prev?.alert_id }));
      setUpdateMsg(res.state === "sent" ? "detailsSent" : "sosNotSent");
    } catch {
      setUpdateMsg("sosNotSent");
    } finally { setBusy(false); }
  }

  async function sentByMistake() {
    setBusy(true); setUpdateMsg(null);
    try {
      const at = spot ?? await whereAmI();
      const res = await api.sosCancel({ session_id: sessionId, alert_id: help?.alert_id, ...(at ?? {}) });
      setHelp(res);
      if (res.cancelled) setPhase("cancelled");
      else setUpdateMsg("sosNotSent");
    } catch {
      setUpdateMsg("sosNotSent");
    } finally { setBusy(false); }
  }

  function pickCameraFile(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (f) { setPhoto(f); setCameraDenied(false); }
  }

  return (
    <section aria-label="Emergency SOS" className="rounded-2xl border-2 border-red-600 bg-white p-4 shadow-sm md:p-5">
      <div className="grid gap-3 lg:grid-cols-[1.2fr_1fr] lg:items-center">
        <div>
          {phase !== "countdown" ? (
            <button
              type="button"
              onPointerDown={startHold}
              onPointerUp={cancelHold}
              onPointerLeave={cancelHold}
              onPointerCancel={cancelHold}
              onKeyDown={(e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) startHold(); }}
              onKeyUp={(e) => { if (e.key === " " || e.key === "Enter") cancelHold(); }}
              disabled={phase === "sending"}
              className="relative flex min-h-14 w-full items-center justify-center gap-2 overflow-hidden rounded-xl bg-red-600 px-5 py-3 text-[1.125rem] font-bold text-white select-none active:scale-[0.99]"
            >
              {phase === "holding" && (
                <span aria-hidden="true" className="absolute inset-y-0 left-0 bg-black/25 transition-[width] duration-75" style={{ width: `${holdPct}%` }} />
              )}
              <span className="relative flex items-center gap-2">
                <Icon name="alert" />
                {phase === "holding" ? `${t(lang, "sosHolding")} (${holdPct}%)` : t(lang, "sosButton")}
              </span>
            </button>
          ) : (
            <div role="alert" className="rounded-xl bg-red-600 p-4 text-white">
              <p className="text-[1.25rem] font-bold">{t(lang, "sosCountdown")} {secondsLeft}s</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button type="button" onClick={() => { clearCountdown(); setPhase("idle"); }} className="btn min-h-12 flex-1 bg-white font-bold text-[#8f1c13]">
                  {t(lang, "cancel")}
                </button>
                <button type="button" onClick={() => void fireSos()} className="btn min-h-12 flex-1 bg-marigold font-bold text-ink">
                  {t(lang, "sosSendNow")}
                </button>
              </div>
            </div>
          )}
          <p className="mt-2 text-xs font-medium text-soft">{t(lang, "sosWarning")} ({t(lang, "sosHold")})</p>
        </div>

        <div className="grid gap-2 sm:grid-cols-2">
          <a href="tel:108" className="btn min-h-14 border-2 border-red-600 bg-red-tint px-3 py-2 text-left text-sm font-bold text-[#8f1c13]">
            <Icon name="phone" />{t(lang, "call108")}
          </a>
          <a href="tel:112" className="btn min-h-14 border-2 border-red-600 bg-red-tint px-3 py-2 text-left text-sm font-bold text-[#8f1c13]">
            <Icon name="phone" />{t(lang, "call112")}
          </a>
        </div>
      </div>

      {phase === "aborted" && (
        <p role="alert" className="mt-3 rounded-xl bg-marigold-tint p-3 font-semibold text-ink">{t(lang, "sosAborted")}</p>
      )}
      {phase === "sending" && (
        <p role="status" className="mt-3 font-semibold text-red-600">{t(lang, "locating")}</p>
      )}
      {phase === "failed" && (
        <p role="alert" className="mt-3 rounded-xl bg-red-600 p-3 font-bold text-white">{t(lang, "sosNotSent")}</p>
      )}
      {phase === "cancelled" && (
        <p role="status" className="mt-3 rounded-xl bg-road-tint p-3 font-semibold text-road-deep">{t(lang, "sosCancelled")}</p>
      )}
      {phase === "sent" && help && (
        <div role="status" className="mt-4 space-y-3 rounded-xl bg-red-tint p-4 text-ink">
          <p className="font-bold text-[#8f1c13]">
            {t(lang, "alertSent")}: {help.sent_to.map((s) => t(lang, `svc_${s}` as Key)).join(", ")} · {help.has_location ? t(lang, "located") : t(lang, "noLocation")}
          </p>
          <div>
            <p className="text-xs font-semibold text-soft">{t(lang, "sosType")}</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {SOS_TYPES.map((tp) => (
                <button key={tp} type="button" onClick={() => setSosType((cur) => (cur === tp ? "" : tp))}
                  className={`btn btn-sm ${sosType === tp ? "bg-red-600 text-white" : "btn-quiet"}`}>
                  {t(lang, `sosType_${tp}` as Key)}
                </button>
              ))}
            </div>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2">
            <label className="text-xs font-medium">{t(lang, "yourName")}
              <input className="field field-sm mt-1" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="text-xs font-medium">{t(lang, "phone")}
              <input className="field field-sm mt-1" value={phone} maxLength={20} inputMode="tel" onChange={(e) => setPhone(e.target.value)} />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn btn-quiet btn-sm"
              onClick={() => (hasPageCamera() ? setCameraOpen(true) : cameraRef.current?.click())}>
              <Icon name="camera" />{t(lang, "sosPhoto")}
            </button>
            <input ref={cameraRef} type="file" accept="image/*" capture="environment" hidden onChange={pickCameraFile} />
            {photo && <span className="text-xs font-medium text-road">{photo.name}</span>}
            {cameraDenied && <span className="text-xs text-soft">{t(lang, "cameraDeniedNote")}</span>}
            <button type="button" disabled={busy || (!sosType && !name.trim() && !phone.trim() && !photo)}
              onClick={() => void sendDetails()} className="btn btn-primary btn-sm ml-auto">
              {t(lang, "sendDetails")}
            </button>
          </div>
          {cameraOpen && <CameraDialog lang={lang} onClose={() => setCameraOpen(false)} onDenied={() => setCameraDenied(true)}
            onPhoto={(f) => { setCameraOpen(false); setPhoto(f); setCameraDenied(false); }} />}
          {updateMsg && <p role="status" className="text-sm font-semibold">{t(lang, updateMsg)}</p>}
          <div className="border-t border-red-200 pt-2">
            <button type="button" disabled={busy} onClick={() => void sentByMistake()} className="link text-sm text-[#8f1c13]">
              {t(lang, "sosMistake")}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

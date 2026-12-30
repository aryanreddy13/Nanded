"""Shared, secure, server-side Sarvam AI real-time voice session router for Web and Mobile (Expo Go).

- Keeps the Sarvam API key and Nyaya Setu VOICE_API_KEY strictly server-side.
- Reads Sarvam credentials privately from %USERPROFILE%/.nyaya-setu/seva-sathi.json.
- Issues short-lived (5 min), rate-limited session IDs; marks single-use ONLY after a
  verified 200 wss:// response from Sarvam (never burns a session on upstream error).
- Serves a full-screen, continuous two-way hands-free audio call UI (en/hi/mr) with
  real AnalyserNode audio waveform, barge-in interruption handling, Mute/Unmute,
  Speaker toggle, End Call, fresh-session Retry, and ZERO API keys in HTML/JS.
"""
import asyncio
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict

log = logging.getLogger("nyaya.mobile_voice")

RUNTIME_BASE = "https://apps.sarvam.ai/api/app-runtime/"
DEFAULT_CONFIG_PATH = Path.home() / ".nyaya-setu" / "seva-sathi.json"
SESSION_TTL_S = 300.0
MAX_SESSIONS = 100
RATE_LIMIT_MAX = 20
RATE_LIMIT_WINDOW_S = 60.0

_VALID_ID = re.compile(r"^[a-zA-Z0-9_-]{1,160}$")
_VALID_PATH = re.compile(r"^[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*/?$")
_VALID_KEY = re.compile(r"^[!-~]{8,1024}$")

_LANG_NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi"}

_COPY = {
    "en": {
        "title": "Seva Sathi",
        "badge": "AI Voice Assistant",
        "hint": "Press Start Call once, then speak naturally in Hindi, Marathi, or English.",
        "start": "Start Call",
        "connecting": "Connecting…",
        "connected": "Connected — waiting for greeting",
        "listening": "Listening…",
        "speaking": "Seva Sathi is speaking…",
        "muted": "Microphone muted",
        "mute": "Mute",
        "unmute": "Unmute",
        "speaker_on": "Speaker On",
        "speaker_off": "Speaker Off",
        "end": "End Call",
        "ended": "Call ended",
        "retry": "Start New Call",
        "mic_denied": "Microphone permission was denied. Allow microphone access in your browser settings and try again.",
        "err_auth": "Sarvam rejected the API key (invalid key or format). Please update your Sarvam Voice Agents API key in .nyaya-setu/seva-sathi.json.",
        "err_generic": "Unable to connect to Seva Sathi right now. Please start a new call.",
        "err_used": "This call session expired or was already used. Tap Start New Call for a fresh session.",
        "note": "Hands-free live audio · Interrupt anytime · No phone number needed",
    },
    "hi": {
        "title": "सेवा साथी",
        "badge": "AI वॉइस सहायक",
        "hint": "एक बार कॉल शुरू करें दबाएँ, फिर हिंदी, मराठी या अंग्रेज़ी में स्वाभाविक रूप से बोलें।",
        "start": "कॉल शुरू करें",
        "connecting": "कनेक्ट हो रहा है…",
        "connected": "जुड़ गया — स्वागत की प्रतीक्षा",
        "listening": "सुन रहा है…",
        "speaking": "सेवा साथी बोल रहा है…",
        "muted": "माइक्रोफ़ोन म्यूट है",
        "mute": "म्यूट",
        "unmute": "अनम्यूट",
        "speaker_on": "स्पीकर चालू",
        "speaker_off": "स्पीकर बंद",
        "end": "कॉल समाप्त करें",
        "ended": "कॉल समाप्त हुआ",
        "retry": "नया कॉल शुरू करें",
        "mic_denied": "माइक्रोफ़ोन की अनुमति नहीं मिली। ब्राउज़र सेटिंग्स में अनुमति दें और फिर से कोशिश करें।",
        "err_auth": "सरवम ने API कुंजी अस्वीकार कर दी (गलत कुंजी या फ़ॉर्मेट)। कृपया .nyaya-setu/seva-sathi.json में सही Sarvam Voice Agents API key डालें।",
        "err_generic": "अभी सेवा साथी से कनेक्ट नहीं हो सका। कृपया नया कॉल शुरू करें।",
        "err_used": "यह कॉल सेशन समाप्त हो गया है या पहले उपयोग हो चुका है। नए सेशन के लिए नया कॉल शुरू करें दबाएँ।",
        "note": "हैंड्स-फ़्री लाइव ऑडियो · कभी भी बीच में बोलें · फ़ोन नंबर की ज़रूरत नहीं",
    },
    "mr": {
        "title": "सेवा साथी",
        "badge": "AI व्हॉइस सहाय्यक",
        "hint": "एकदा कॉल सुरू करा दाबा, नंतर मराठी, हिंदी किंवा इंग्रजीत नैसर्गिकपणे बोला.",
        "start": "कॉल सुरू करा",
        "connecting": "जोडले जात आहे…",
        "connected": "जोडले गेले — स्वागताची प्रतीक्षा",
        "listening": "ऐकत आहे…",
        "speaking": "सेवा साथी बोलत आहे…",
        "muted": "मायक्रोफोन म्यूट आहे",
        "mute": "म्यूट",
        "unmute": "अनम्यूट",
        "speaker_on": "स्पीकर सुरू",
        "speaker_off": "स्पीकर बंद",
        "end": "कॉल बंद करा",
        "ended": "कॉल संपला",
        "retry": "नवीन कॉल सुरू करा",
        "mic_denied": "मायक्रोफोनची परवानगी नाकारली गेली. ब्राउझर सेटिंग्जमध्ये परवानगी देऊन पुन्हा प्रयत्न करा.",
        "err_auth": "सरवमने API की नाकारली (चुकीची की किंवा फॉरमॅट). कृपया .nyaya-setu/seva-sathi.json मध्ये योग्य Sarvam Voice Agents API key टाका.",
        "err_generic": "आता सेवा साथीशी जोडता आले नाही. कृपया नवीन कॉल सुरू करा.",
        "err_used": "हे कॉल सत्र कालबाह्य झाले आहे किंवा आधीच वापरले आहे. नवीन सत्रासाठी नवीन कॉल सुरू करा दाबा.",
        "note": "हँड्स-फ्री लाइव्ह ऑडिओ · कधीही मध्ये बोला · फोन नंबरची गरज नाही",
    },
}


class MobileSessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["en", "hi", "mr"] = "en"


@dataclass
class VoiceSession:
    session_id: str
    language: str
    expires_at: float
    in_flight: bool = False
    signed_url_used: bool = False


def _load_sarvam_config(config_path: Path) -> dict | None:
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    for k in ("appId", "orgId", "workspaceId"):
        if not isinstance(data.get(k), str) or not _VALID_ID.fullmatch(data[k]):
            return None
    api_key = data.get("apiKey")
    if not isinstance(api_key, str) or not _VALID_KEY.fullmatch(api_key):
        return None
    session_path = data.get("sessionPath") or f"orgs/{data['orgId']}/workspaces/{data['workspaceId']}/apps/{data['appId']}/url"
    if not isinstance(session_path, str) or not _VALID_PATH.fullmatch(session_path):
        return None
    method = data.get("sessionMethod") or "GET"
    if method not in ("GET", "POST"):
        return None
    return {
        "orgId": data["orgId"],
        "workspaceId": data["workspaceId"],
        "appId": data["appId"],
        "apiKey": api_key,
        "sessionPath": session_path,
        "sessionMethod": method,
        # Phone calls use this version too. Without it Sarvam takes the latest saved one, which may not be deployed yet.
        "appVersion": data["appVersion"] if type(data.get("appVersion")) is int else None,
    }


def _render_call_html(session_id: str, lang: str) -> str:
    c = _COPY.get(lang, _COPY["en"])
    lang_name = _LANG_NAMES.get(lang, "English")
    copy_json = json.dumps(c, ensure_ascii=False).replace("</", "<\\/")
    sid_json = json.dumps(session_id)
    lang_json = json.dumps(lang)
    lang_name_json = json.dumps(lang_name)
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{c["title"]} · {c["badge"]}</title>
<style>
  :root {{ --marigold:#ffd452; --road:#0a5c43; --road-dark:#074230; --ink:#0f1f19; --muted-ink:#4b5d55; --red:#d92d20; --red-bg:#fee4e2; --blue:#1d4ed8; --amber:#b54708; --bg:#0d1f19; --card:#132b23; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; background:radial-gradient(circle at 50% 20%,#16382d 0%,var(--bg) 68%); color:#fff; min-height:100dvh; display:flex; flex-direction:column; justify-content:space-between; }}
  header {{ padding:26px 20px 8px; text-align:center; }}
  .badge {{ display:inline-block; background:var(--marigold); color:var(--ink); font-size:12px; font-weight:800; padding:5px 12px; border-radius:999px; letter-spacing:.03em; }}
  h1 {{ margin:12px 0 4px; font-size:32px; line-height:1.15; letter-spacing:-.01em; }}
  header p {{ margin:4px auto 0; max-width:34ch; font-size:15px; line-height:1.45; color:#cde0d8; }}
  main {{ flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:16px 20px 24px; gap:18px; }}
  .avatar-wrap {{ position:relative; width:148px; height:148px; display:flex; align-items:center; justify-content:center; }}
  .ring {{ position:absolute; inset:0; border-radius:50%; border:3px solid rgba(255,212,82,.25); opacity:0; transform:scale(1); transition:opacity .25s; }}
  .avatar-wrap.listening .ring {{ opacity:1; border-color:rgba(16,185,129,.55); animation:ripple 1.8s infinite ease-out; }}
  .avatar-wrap.speaking .ring {{ opacity:1; border-color:rgba(96,165,250,.7); animation:ripple 1.0s infinite ease-out; }}
  .avatar-wrap.connecting .ring {{ opacity:1; border-color:rgba(255,212,82,.7); animation:ripple 1.2s infinite ease-out; }}
  @keyframes ripple {{ 0% {{ transform:scale(.95); opacity:.9; }} 100% {{ transform:scale(1.38); opacity:0; }} }}
  .avatar {{ width:124px; height:124px; border-radius:50%; background:linear-gradient(145deg,#0f7a5a,#074230); border:3px solid rgba(255,255,255,.16); display:flex; align-items:center; justify-content:center; box-shadow:0 16px 40px rgba(0,0,0,.4); z-index:1; }}
  .avatar-wrap.speaking .avatar {{ background:linear-gradient(145deg,#2563eb,#1e3a8a); }}
  .avatar-wrap.connecting .avatar {{ background:linear-gradient(145deg,#d97706,#92400e); }}
  .avatar-wrap.muted .avatar {{ background:linear-gradient(145deg,#475467,#344054); }}
  .avatar-wrap.ended .avatar {{ background:linear-gradient(145deg,#344054,#1d2939); }}
  .avatar svg {{ width:54px; height:54px; fill:#fff; }}
  .wave {{ display:flex; align-items:center; justify-content:center; gap:6px; height:40px; width:200px; }}
  .bar {{ width:6px; height:6px; border-radius:999px; background:rgba(255,255,255,.28); transition:height 70ms linear, background .15s; }}
  .wave.listening .bar {{ background:#34d399; }}
  .wave.speaking .bar {{ background:#60a5fa; }}
  .state {{ font-size:21px; font-weight:700; text-align:center; min-height:30px; }}
  .timer {{ font-variant-numeric:tabular-nums; font-size:19px; font-weight:600; color:#a9c4b9; min-height:26px; }}
  .error {{ max-width:440px; background:var(--red-bg); color:#912018; padding:14px 18px; border-radius:14px; font-weight:600; text-align:center; font-size:15px; line-height:1.4; }}
  .controls {{ display:flex; flex-wrap:wrap; gap:12px; justify-content:center; width:100%; max-width:460px; margin-top:4px; }}
  button {{ min-height:58px; min-width:130px; padding:12px 20px; border:0; border-radius:16px; font-size:17px; font-weight:700; cursor:pointer; flex:1; transition:transform .1s, opacity .15s; }}
  button:active {{ transform:scale(.98); }}
  button:disabled {{ opacity:.45; cursor:not-allowed; }}
  .primary {{ background:var(--marigold); color:var(--ink); }}
  .secondary {{ background:rgba(255,255,255,.14); color:#fff; border:1px solid rgba(255,255,255,.18); }}
  .danger {{ background:var(--red); color:#fff; }}
  footer {{ text-align:center; padding:14px 20px calc(14px + env(safe-area-inset-bottom)); font-size:13px; color:#9eb8ad; border-top:1px solid rgba(255,255,255,.08); }}
  [hidden] {{ display:none !important; }}
</style>
</head>
<body>
<header>
  <span class="badge">{c["badge"]}</span>
  <h1>{c["title"]}</h1>
  <p>{c["hint"]}</p>
</header>
<main>
  <div id="avatarWrap" class="avatar-wrap" aria-hidden="true">
    <div class="ring"></div>
    <div class="avatar">
      <svg viewBox="0 0 24 24"><path d="M12 14a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3Zm5-3a1 1 0 1 0-2 0 3 3 0 0 1-6 0 1 1 0 1 0-2 0 5 5 0 0 0 4 4.9V19H9a1 1 0 1 0 0 2h6a1 1 0 1 0 0-2h-2v-3.1A5 5 0 0 0 17 11Z"/></svg>
    </div>
  </div>
  <div id="wave" class="wave" aria-hidden="true">
    <span class="bar"></span><span class="bar"></span><span class="bar"></span><span class="bar"></span>
    <span class="bar"></span><span class="bar"></span><span class="bar"></span><span class="bar"></span>
    <span class="bar"></span>
  </div>
  <div id="state" class="state" role="status" aria-live="polite">{c["start"]}</div>
  <div id="timer" class="timer">00:00</div>
  <div id="error" class="error" role="alert" hidden></div>
  <div class="controls">
    <button id="btnStart" class="primary" type="button">{c["start"]}</button>
    <button id="btnMute" class="secondary" type="button" hidden>{c["mute"]}</button>
    <button id="btnSpeaker" class="secondary" type="button" hidden>{c["speaker_on"]}</button>
    <button id="btnEnd" class="danger" type="button" hidden>{c["end"]}</button>
    <button id="btnRetry" class="primary" type="button" hidden>{c["retry"]}</button>
  </div>
</main>
<footer>{c["note"]}</footer>
<script>
(() => {{
  const C = {copy_json};
  const LANG = {lang_json};
  const LANG_NAME = {lang_name_json};
  let SID = {sid_json};

  const avatarWrap = document.getElementById("avatarWrap");
  const waveEl = document.getElementById("wave");
  const bars = Array.from(waveEl.querySelectorAll(".bar"));
  const stateEl = document.getElementById("state");
  const timerEl = document.getElementById("timer");
  const errEl = document.getElementById("error");
  const btnStart = document.getElementById("btnStart");
  const btnMute = document.getElementById("btnMute");
  const btnSpeaker = document.getElementById("btnSpeaker");
  const btnEnd = document.getElementById("btnEnd");
  const btnRetry = document.getElementById("btnRetry");

  let ws = null, mediaStream = null, inCtx = null, outCtx = null, outGain = null;
  let procNode = null, srcNode = null, inAnalyser = null, outAnalyser = null;
  let activeSources = [];
  let pendingChunks = [];
  let playbackPrimed = false;
  let flushTimerId = null;
  let speakingHoldId = null;
  let silenceTimerId = null;
  let resampleIdx = 0;
  let inByteBuf = [];
  let rafId = null, timerId = null, startMs = 0, playAt = 0;
  let muted = false, speakerOn = true, active = false, mode = "idle", starting = false;
  let sessionConsumed = false;
  const PREBUFFER_S = 0.28;      // absorbs WebSocket burst jitter without noticeable delay
  const UNDERRUN_LEAD_S = 0.16;  // re-prime margin after a genuine network stall
  const MIC_RATE = 16000;
  const MIC_CHUNK_BYTES = 960;   // 30 ms of 16 kHz Int16 PCM (matches Sarvam SDK)
  const SILENCE_B64 = btoa(String.fromCharCode(...new Uint8Array(MIC_CHUNK_BYTES)));

  function setMode(m, text) {{
    mode = m;
    avatarWrap.className = "avatar-wrap " + m;
    waveEl.className = "wave " + m;
    stateEl.textContent = text;
  }}
  function showError(msg) {{
    errEl.textContent = msg;
    errEl.hidden = false;
  }}
  function fmt(s) {{
    const m = Math.floor(s / 60), r = s % 60;
    return String(m).padStart(2, "0") + ":" + String(r).padStart(2, "0");
  }}
  function stopTimer() {{ if (timerId) {{ clearInterval(timerId); timerId = null; }} }}
  function startTimer() {{
    stopTimer(); startMs = Date.now(); timerEl.textContent = "00:00";
    timerId = setInterval(() => {{ timerEl.textContent = fmt(Math.floor((Date.now() - startMs) / 1000)); }}, 1000);
  }}
  function stopMeter() {{
    if (rafId) {{ cancelAnimationFrame(rafId); rafId = null; }}
    bars.forEach(b => {{ b.style.height = "6px"; }});
  }}
  function startMeter() {{
    stopMeter();
    const buf = new Uint8Array(64);
    function tick() {{
      if (!active) return;
      let level = 0;
      const an = mode === "speaking" ? outAnalyser : (mode === "listening" && !muted ? inAnalyser : null);
      if (an) {{
        an.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) {{ const v = (buf[i] - 128) / 128; sum += v * v; }}
        level = Math.min(1, Math.sqrt(sum / buf.length) * 4.5);
      }}
      bars.forEach((b, i) => {{
        const shape = 1 - Math.abs(i - 4) / 5;
        const h = level > 0.03 ? Math.max(6, Math.round(6 + level * 32 * shape)) : 6;
        b.style.height = h + "px";
      }});
      rafId = requestAnimationFrame(tick);
    }}
    rafId = requestAnimationFrame(tick);
  }}
  function clearFlushTimer() {{ if (flushTimerId) {{ clearTimeout(flushTimerId); flushTimerId = null; }} }}
  function clearSpeakingHold() {{ if (speakingHoldId) {{ clearTimeout(speakingHoldId); speakingHoldId = null; }} }}
  function stopSilenceLoop() {{ if (silenceTimerId) {{ clearInterval(silenceTimerId); silenceTimerId = null; }} }}
  function startSilenceLoop() {{
    if (silenceTimerId) return;
    silenceTimerId = setInterval(() => {{
      if (!active || !muted || !ws || ws.readyState !== WebSocket.OPEN) return;
      ws.send(JSON.stringify({{ type:"client.media.audio_chunk", origin:"client", timestamp:Date.now()/1000, audio_base64:SILENCE_B64, format:"audio/wav", sample_rate:MIC_RATE }}));
    }}, 30);
  }}
  function stopPlayback() {{
    clearFlushTimer();
    clearSpeakingHold();
    pendingChunks = [];
    playbackPrimed = false;
    activeSources.forEach(s => {{ try {{ s.onended = null; s.stop(); s.disconnect(); }} catch {{}} }});
    activeSources = [];
    if (outCtx) playAt = outCtx.currentTime;
    else playAt = 0;
  }}
  function toBase64(u8) {{
    let bin = ""; for (let i = 0; i < u8.length; i += 0x8000) bin += String.fromCharCode(...u8.subarray(i, i + 0x8000));
    return btoa(bin);
  }}
  function resampleTo16kPcm16(float32, srcRate) {{
    if (srcRate === MIC_RATE) {{
      const out = new Uint8Array(float32.length * 2);
      const dv = new DataView(out.buffer);
      for (let i = 0; i < float32.length; i++) {{
        const s = Math.max(-1, Math.min(1, float32[i]));
        dv.setInt16(i * 2, s < 0 ? s * 32768 : s * 32767, true);
      }}
      return out;
    }}
    const ratio = srcRate / MIC_RATE;
    const samples = [];
    let pos = resampleIdx;
    while (pos < float32.length) {{
      const idx = Math.floor(pos);
      const frac = pos - idx;
      const s0 = float32[idx] || 0;
      const s1 = idx + 1 < float32.length ? float32[idx + 1] : s0;
      const val = Math.max(-1, Math.min(1, s0 + (s1 - s0) * frac));
      samples.push(val < 0 ? val * 32768 : val * 32767);
      pos += ratio;
    }}
    resampleIdx = pos - float32.length;
    const out = new Uint8Array(samples.length * 2);
    const dv = new DataView(out.buffer);
    for (let i = 0; i < samples.length; i++) dv.setInt16(i * 2, samples[i], true);
    return out;
  }}
  function sendMicBytes(chunk) {{
    for (let i = 0; i < chunk.length; i++) inByteBuf.push(chunk[i]);
    while (inByteBuf.length >= MIC_CHUNK_BYTES && ws && ws.readyState === WebSocket.OPEN && !muted) {{
      const slice = new Uint8Array(inByteBuf.splice(0, MIC_CHUNK_BYTES));
      ws.send(JSON.stringify({{ type:"client.media.audio_chunk", origin:"client", timestamp:Date.now()/1000, audio_base64:toBase64(slice), format:"audio/wav", sample_rate:MIC_RATE }}));
    }}
  }}
  function scheduleBuffer(buf) {{
    if (!outCtx || !outGain) return;
    const src = outCtx.createBufferSource();
    src.buffer = buf;
    src.connect(outGain);
    const now = outCtx.currentTime;
    if (!playbackPrimed || playAt < now - 0.01) {{
      playAt = now + (playbackPrimed ? UNDERRUN_LEAD_S : PREBUFFER_S);
      playbackPrimed = true;
    }}
    activeSources.push(src);
    src.onended = () => {{
      activeSources = activeSources.filter(x => x !== src);
      if (active && activeSources.length === 0 && pendingChunks.length === 0 && mode === "speaking") {{
        clearSpeakingHold();
        speakingHoldId = setTimeout(() => {{
          if (active && activeSources.length === 0 && pendingChunks.length === 0 && mode === "speaking") {{
            setMode(muted ? "muted" : "listening", muted ? C.muted : C.listening);
          }}
        }}, 180);
      }}
    }};
    src.start(playAt);
    playAt += buf.duration;
  }}
  function flushPending() {{
    clearFlushTimer();
    while (pendingChunks.length) scheduleBuffer(pendingChunks.shift());
  }}
  function playPcmBase64(b64, rate) {{
    if (!outCtx || !outGain || !b64) return;
    if (outCtx.state === "suspended") outCtx.resume().catch(() => {{}});
    clearSpeakingHold();
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    let offset = 0, sr = rate || 16000;
    if (bytes.length > 44 && bytes[0] === 0x52 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x46) {{
      const dv = new DataView(bytes.buffer);
      sr = dv.getUint32(24, true) || sr;
      offset = 44;
    }}
    const usable = Math.floor((bytes.length - offset) / 2);
    if (usable <= 0) return;
    const aligned = bytes.buffer.slice(offset, offset + usable * 2);
    const pcm = new Int16Array(aligned);
    const buf = outCtx.createBuffer(1, pcm.length, sr);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    if (!playbackPrimed) {{
      pendingChunks.push(buf);
      const bufferedS = pendingChunks.reduce((acc, b) => acc + b.duration, 0);
      if (bufferedS >= PREBUFFER_S) {{
        flushPending();
      }} else if (!flushTimerId) {{
        flushTimerId = setTimeout(flushPending, 220);
      }}
    }} else {{
      scheduleBuffer(buf);
    }}
  }}
  function cleanup(endedText) {{
    active = false; starting = false; resampleIdx = 0; inByteBuf = [];
    stopTimer(); stopMeter(); stopSilenceLoop(); stopPlayback();
    try {{ if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({{ type:"client.action.interaction_end", origin:"client", timestamp:Date.now()/1000 }})); }} catch {{}}
    try {{ if (ws) {{ ws.close(); ws = null; }} }} catch {{}}
    try {{ if (procNode) {{ procNode.disconnect(); procNode.onaudioprocess = null; procNode = null; }} }} catch {{}}
    try {{ if (srcNode) {{ srcNode.disconnect(); srcNode = null; }} }} catch {{}}
    try {{ if (mediaStream) {{ mediaStream.getTracks().forEach(t => t.stop()); mediaStream = null; }} }} catch {{}}
    try {{ if (inCtx) {{ inCtx.close(); inCtx = null; }} }} catch {{}}
    try {{ if (outCtx) {{ outCtx.close(); outCtx = null; }} }} catch {{}}
    inAnalyser = null; outAnalyser = null; outGain = null;
    btnMute.hidden = true; btnSpeaker.hidden = true; btnEnd.hidden = true; btnStart.hidden = true; btnRetry.hidden = false;
    setMode("ended", endedText || C.ended);
  }}
  async function mintFreshSession() {{
    const res = await fetch("/voice/mobile/session", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ language: LANG }}),
      cache: "no-store",
    }});
    if (!res.ok) throw new Error("FRESH_SESSION_FAIL");
    const data = await res.json();
    if (!data || !data.session_id) throw new Error("FRESH_SESSION_INVALID");
    SID = data.session_id;
    sessionConsumed = false;
    if (history && history.replaceState) {{
      history.replaceState(null, "", "/voice/mobile/call/" + encodeURIComponent(SID));
    }}
  }}
  async function startCall(forceFresh) {{
    if (active || starting) return;
    starting = true;
    errEl.hidden = true;
    btnStart.hidden = true; btnRetry.hidden = true;
    setMode("connecting", C.connecting);
    try {{
      if (forceFresh || sessionConsumed) {{
        await mintFreshSession();
      }}
    }} catch {{
      starting = false;
      btnRetry.hidden = false;
      setMode("ended", C.ended);
      showError(C.err_generic);
      return;
    }}
    try {{
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error("MIC_UNSUPPORTED");
      mediaStream = await navigator.mediaDevices.getUserMedia({{ audio: {{ echoCancellation:true, noiseSuppression:true, autoGainControl:true }} }});
    }} catch {{
      cleanup(C.ended);
      showError(C.mic_denied);
      return;
    }}
    let signed;
    try {{
      const res = await fetch("/voice/mobile/call/" + encodeURIComponent(SID) + "/signed-url", {{ cache:"no-store" }});
      if (res.status === 403 || res.status === 404) {{
        sessionConsumed = true;
        cleanup(C.ended);
        showError(C.err_used);
        return;
      }}
      if (!res.ok) {{
        let errData = null;
        try {{ errData = await res.json(); }} catch {{}}
        cleanup(C.ended);
        if (errData && errData.error_code === "sarvam_auth_failed") {{
          showError(C.err_auth);
        }} else {{
          showError(C.err_generic);
        }}
        return;
      }}
      signed = await res.json();
      if (!signed || !signed.url) throw new Error("NO_WS_URL");
      sessionConsumed = true;
    }} catch {{
      cleanup(C.ended);
      showError(C.err_generic);
      return;
    }}
    let wsOpened = false;
    try {{
      active = true; starting = false; muted = false; speakerOn = true; playAt = 0;
      btnMute.hidden = false; btnSpeaker.hidden = false; btnEnd.hidden = false;
      btnMute.textContent = C.mute;
      btnSpeaker.textContent = C.speaker_on;
      const AC = window.AudioContext || window.webkitAudioContext;
      inCtx = new AC();
      outCtx = new AC();
      if (inCtx.state === "suspended") await inCtx.resume().catch(() => {{}});
      if (outCtx.state === "suspended") await outCtx.resume().catch(() => {{}});
      outGain = outCtx.createGain();
      outGain.gain.value = 1;
      outAnalyser = outCtx.createAnalyser();
      outAnalyser.fftSize = 128;
      outGain.connect(outAnalyser);
      outAnalyser.connect(outCtx.destination);
      inAnalyser = inCtx.createAnalyser();
      inAnalyser.fftSize = 128;
      ws = new WebSocket(signed.url);
      ws.onopen = () => {{
        if (!active || !ws) return;
        wsOpened = true;
        ws.send(JSON.stringify({{ type:"client.action.interaction_start", origin:"client", timestamp:Date.now()/1000, initial_language_name:LANG_NAME }}));
        srcNode = inCtx.createMediaStreamSource(mediaStream);
        srcNode.connect(inAnalyser);
        procNode = inCtx.createScriptProcessor(4096, 1, 1);
        procNode.onaudioprocess = (ev) => {{
          if (!active || muted || !ws || ws.readyState !== WebSocket.OPEN) return;
          sendMicBytes(resampleTo16kPcm16(ev.inputBuffer.getChannelData(0), inCtx.sampleRate));
        }};
        inAnalyser.connect(procNode);
        procNode.connect(inCtx.destination);
        startTimer();
        startMeter();
        setMode("connected", C.connected);
      }};
      ws.onmessage = (ev) => {{
        if (!active) return;
        let msg; try {{ msg = JSON.parse(ev.data); }} catch {{ return; }}
        if (msg.type === "server.system.ping") {{
          if (ws && ws.readyState === WebSocket.OPEN)
            ws.send(JSON.stringify({{ type:"client.system.pong", origin:"client", timestamp:Date.now()/1000, event_id:msg.event_id }}));
        }} else if (msg.type === "server.action.interaction_connected") {{
          setMode(muted ? "muted" : "listening", muted ? C.muted : C.listening);
        }} else if (msg.type === "server.event.user_interrupt") {{
          stopPlayback();
          setMode(muted ? "muted" : "listening", muted ? C.muted : C.listening);
        }} else if (msg.type === "server.media.audio_chunk" || msg.type === "server.media.audio") {{
          if (msg.audio_base64) {{
            setMode("speaking", C.speaking);
            playPcmBase64(msg.audio_base64, msg.sample_rate || 16000);
          }} else if (msg.status === "completed" && pendingChunks.length) {{
            flushPending();
          }}
        }} else if (msg.type === "server.action.interaction_end") {{
          cleanup(C.ended);
        }}
      }};
      ws.onerror = () => {{
        if (active) {{
          cleanup(C.ended);
          showError(wsOpened ? C.err_generic : (C.err_generic + " (WebSocket rejected before open)"));
        }}
      }};
      ws.onclose = (ev) => {{
        if (active) {{
          cleanup(C.ended);
          if (!wsOpened && ev && ev.code && ev.code !== 1000) {{
            showError(C.err_generic + " (code " + ev.code + ")");
          }}
        }}
      }};
    }} catch (err) {{
      cleanup(C.ended);
      showError(C.err_generic + (err && err.name ? " (" + err.name + ")" : ""));
    }}
  }}
  btnStart.addEventListener("click", () => startCall(false));
  btnRetry.addEventListener("click", () => startCall(true));
  btnMute.addEventListener("click", () => {{
    muted = !muted;
    btnMute.textContent = muted ? C.unmute : C.mute;
    if (muted) {{ inByteBuf = []; startSilenceLoop(); }} else {{ stopSilenceLoop(); }}
    setMode(muted ? "muted" : (activeSources.length ? "speaking" : "listening"), muted ? C.muted : (activeSources.length ? C.speaking : C.listening));
  }});
  btnSpeaker.addEventListener("click", () => {{
    speakerOn = !speakerOn;
    if (outGain) outGain.gain.value = speakerOn ? 1 : 0;
    btnSpeaker.textContent = speakerOn ? C.speaker_on : C.speaker_off;
  }});
  btnEnd.addEventListener("click", () => {{
    cleanup(C.ended);
    try {{ if (window.parent && window.parent !== window) window.parent.postMessage({{ type:"nyaya-voice-ended" }}, "*"); }} catch {{}}
  }});
  window.addEventListener("pagehide", () => cleanup(C.ended));
}})();
</script>
</body>
</html>"""


def _public_origin(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "127.0.0.1:8001"
    return f"{proto}://{host}".rstrip("/")


def _cors_headers(request: Request) -> dict[str, str]:
    origin = request.headers.get("origin") or ""
    if origin.startswith(("http://localhost:", "http://127.0.0.1:", "http://192.168.", "exp://")):
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
            "Vary": "Origin",
        }
    return {}


def make_mobile_voice_router(
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
    transport: httpx.AsyncBaseTransport | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/voice/mobile", tags=["mobile-voice"])
    sessions: dict[str, VoiceSession] = {}
    hits: dict[str, list[float]] = {}
    lock = asyncio.Lock()

    async def _rate_limit(client_ip: str) -> None:
        now = time.monotonic()
        cutoff = now - RATE_LIMIT_WINDOW_S
        async with lock:
            arr = [t for t in hits.get(client_ip, []) if t > cutoff]
            if len(arr) >= RATE_LIMIT_MAX:
                raise HTTPException(429, "Too many voice session requests. Please wait a minute.")
            arr.append(now)
            hits[client_ip] = arr

    @router.get("/status", include_in_schema=False)
    async def mobile_status(request: Request) -> JSONResponse:
        cfg = _load_sarvam_config(config_path)
        headers = {"Cache-Control": "no-store", **_cors_headers(request)}
        return JSONResponse({"configured": cfg is not None}, headers=headers)

    @router.options("/session", include_in_schema=False)
    async def mobile_session_options(request: Request) -> Response:
        return Response(status_code=204, headers=_cors_headers(request))

    @router.post("/session", include_in_schema=False)
    async def create_mobile_session(body: MobileSessionIn, request: Request) -> JSONResponse:
        client_ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")
        await _rate_limit(client_ip)

        cfg = _load_sarvam_config(config_path)
        if cfg is None:
            raise HTTPException(503, "Sarvam voice agent is not configured on the server.")

        now = time.monotonic()
        async with lock:
            expired = [k for k, v in sessions.items() if v.expires_at <= now]
            for k in expired:
                sessions.pop(k, None)
            if len(sessions) >= MAX_SESSIONS:
                raise HTTPException(429, "Voice service is busy. Please try again shortly.")
            sid = secrets.token_urlsafe(24)
            sessions[sid] = VoiceSession(session_id=sid, language=body.language, expires_at=now + SESSION_TTL_S)

        call_url = f"{_public_origin(request)}/voice/mobile/call/{sid}"
        log.info("mobile_voice_session created lang=%s", body.language)
        return JSONResponse(
            {"session_id": sid, "call_url": call_url, "expires_in_s": int(SESSION_TTL_S)},
            headers={"Cache-Control": "no-store", **_cors_headers(request)},
        )

    @router.get("/call/{session_id}", include_in_schema=False)
    async def mobile_call_page(session_id: str) -> HTMLResponse:
        now = time.monotonic()
        async with lock:
            s = sessions.get(session_id)
            if s is None or s.expires_at <= now:
                sessions.pop(session_id, None)
                raise HTTPException(404, "Voice session expired or not found.")
            lang = s.language
        return HTMLResponse(
            content=_render_call_html(session_id, lang),
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            },
        )

    @router.get("/call/{session_id}/signed-url", include_in_schema=False)
    async def mobile_signed_url(session_id: str) -> JSONResponse:
        now = time.monotonic()
        async with lock:
            s = sessions.get(session_id)
            if s is None or s.expires_at <= now or s.signed_url_used:
                sessions.pop(session_id, None)
                raise HTTPException(403, "Voice session already used or expired.")
            if s.in_flight:
                raise HTTPException(409, "Voice session connection already in progress.")
            s.in_flight = True

        async def _release_in_flight() -> None:
            async with lock:
                cur = sessions.get(session_id)
                if cur is not None:
                    cur.in_flight = False

        cfg = _load_sarvam_config(config_path)
        if cfg is None:
            await _release_in_flight()
            raise HTTPException(503, "Sarvam voice agent is not configured on the server.")

        target_url = f"{RUNTIME_BASE}{cfg['sessionPath']}"
        try:
            async with httpx.AsyncClient(
                transport=transport,
                trust_env=False,
                follow_redirects=False,
                timeout=httpx.Timeout(12.0, connect=4.0),
            ) as client:
                resp = await client.request(
                    cfg["sessionMethod"],
                    target_url,
                    params={"interaction_type": "call"} | ({"version": str(cfg["appVersion"])} if cfg["appVersion"] else {}),
                    headers={"X-API-Key": cfg["apiKey"], "Accept": "application/json"},
                )
        except httpx.TimeoutException:
            await _release_in_flight()
            log.warning("mobile_voice_signed_url status=504")
            return JSONResponse(
                {"error_code": "sarvam_timeout", "detail": "Voice session service timed out."},
                status_code=504,
                headers={"Cache-Control": "no-store"},
            )
        except httpx.HTTPError:
            await _release_in_flight()
            log.warning("mobile_voice_signed_url status=502")
            return JSONResponse(
                {"error_code": "sarvam_unreachable", "detail": "Voice session service unreachable."},
                status_code=502,
                headers={"Cache-Control": "no-store"},
            )

        if resp.status_code in (401, 403):
            await _release_in_flight()
            log.warning("mobile_voice_signed_url upstream_auth_status=%d", resp.status_code)
            return JSONResponse(
                {"error_code": "sarvam_auth_failed", "detail": "Sarvam API key was rejected."},
                status_code=502,
                headers={"Cache-Control": "no-store"},
            )

        if resp.status_code != 200:
            await _release_in_flight()
            log.warning("mobile_voice_signed_url upstream_status=%d", resp.status_code)
            return JSONResponse(
                {"error_code": "sarvam_upstream_error", "detail": "Unable to open Sarvam voice session."},
                status_code=502,
                headers={"Cache-Control": "no-store"},
            )

        raw = resp.text
        if not raw or cfg["apiKey"] in raw:
            await _release_in_flight()
            log.warning("mobile_voice_signed_url invalid_or_key_echoed")
            raise HTTPException(502, "Invalid voice session response.")

        try:
            data = resp.json()
        except ValueError:
            await _release_in_flight()
            raise HTTPException(502, "Invalid voice session response.") from None

        ws_url = data.get("url") if isinstance(data, dict) else None
        ref_id = data.get("reference_id") if isinstance(data, dict) else None
        if not isinstance(ws_url, str) or not ws_url.startswith("wss://"):
            await _release_in_flight()
            raise HTTPException(502, "Invalid voice WebSocket URL.")

        # Official Sarvam SDK appends user_identifier, user_identifier_type, and interaction_type;
        # without them Sarvam's WebSocket gateway rejects the handshake with HTTP 403.
        parsed_ws = urlparse(ws_url)
        ws_params = dict(parse_qsl(parsed_ws.query, keep_blank_values=True))
        ws_params.setdefault("user_identifier", f"nyaya-{session_id[:16]}")
        ws_params.setdefault("user_identifier_type", "custom")
        ws_params.setdefault("interaction_type", "call")
        ws_url = urlunparse(parsed_ws._replace(query=urlencode(ws_params)))

        # Mark single-use ONLY after a verified 200 wss:// response from Sarvam.
        async with lock:
            cur = sessions.get(session_id)
            if cur is not None:
                cur.in_flight = False
                cur.signed_url_used = True

        log.info("mobile_voice_signed_url status=200")
        return JSONResponse(
            {"url": ws_url, "reference_id": ref_id},
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    return router

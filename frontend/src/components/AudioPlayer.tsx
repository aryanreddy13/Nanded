import { useEffect, useRef, useState } from "react";
import { t } from "../i18n";
import type { Lang } from "../api/client";

function fmt(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

interface Props {
  src: string;
  lang: Lang;
  autoPlayOnce?: boolean;
  muted?: boolean;
}

export function AudioPlayer({ src, lang, autoPlayOnce = false, muted = false }: Props) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const autoPlayedRef = useRef(false);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);
  const [current, setCurrent] = useState(0);
  const [speed, setSpeed] = useState<1 | 1.25>(1);

  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;
    el.playbackRate = speed;
  }, [speed]);

  useEffect(() => {
    const el = audioRef.current;
    if (!el || !autoPlayOnce || muted || autoPlayedRef.current) return;
    autoPlayedRef.current = true;
    const p = el.play?.();
    if (p && typeof p.then === "function") {
      p.then(() => setPlaying(true)).catch(() => {});
    }
  }, [autoPlayOnce, muted, src]);

  function togglePlay() {
    const el = audioRef.current;
    if (!el) return;
    if (playing) {
      el.pause?.();
      setPlaying(false);
    } else {
      const p = el.play?.();
      setPlaying(true);
      if (p && typeof p.catch === "function") {
        p.catch(() => setPlaying(false));
      }
    }
  }

  function toggleSpeed() {
    setSpeed((s) => (s === 1 ? 1.25 : 1));
  }

  return (
    <div className="mt-1.5 flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-xs text-slate-700">
      <audio
        ref={audioRef}
        src={src}
        preload="metadata"
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || 0)}
        onTimeUpdate={(e) => setCurrent(e.currentTarget.currentTime || 0)}
        onEnded={() => {
          setPlaying(false);
          setCurrent(0);
        }}
      />
      <button
        type="button"
        onClick={togglePlay}
        aria-label={playing ? t(lang, "pauseAudio") : t(lang, "playAudio")}
        className="rounded bg-sky-700 px-2 py-0.5 font-medium text-white hover:bg-sky-800"
      >
        {playing ? "⏸" : "▶"}
      </button>
      <input
        type="range"
        min={0}
        max={duration || 1}
        step={0.1}
        value={Math.min(current, duration || 1)}
        aria-label="Audio progress"
        onChange={(e) => {
          const v = Number(e.target.value);
          setCurrent(v);
          if (audioRef.current) audioRef.current.currentTime = v;
        }}
        className="h-1 flex-1 accent-sky-700"
      />
      <span className="tabular-nums text-[11px] text-slate-600">
        {fmt(current)} / {fmt(duration)}
      </span>
      <button
        type="button"
        onClick={toggleSpeed}
        aria-label={t(lang, "speedAudio")}
        className="rounded border bg-white px-1.5 py-0.5 text-[11px] font-medium hover:bg-slate-100"
      >
        {speed}x
      </button>
    </div>
  );
}

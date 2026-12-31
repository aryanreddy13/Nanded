import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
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
    <div className="mt-2 flex w-full min-w-56 items-center gap-2.5 text-xs">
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
        className="btn btn-primary size-10 min-h-0 shrink-0 rounded-full p-0"
      >
        <Icon name={playing ? "pause" : "play"} size={20} />
      </button>
      <input
        type="range"
        min={0}
        max={duration || 1}
        step={0.1}
        value={Math.min(current, duration || 1)}
        aria-label={t(lang, "audioProgress")}
        onChange={(e) => {
          const v = Number(e.target.value);
          setCurrent(v);
          if (audioRef.current) audioRef.current.currentTime = v;
        }}
        className="h-1 min-w-0 flex-1"
      />
      <span className="whitespace-nowrap">
        {fmt(current)} / {fmt(duration)}
      </span>
      <button
        type="button"
        onClick={toggleSpeed}
        aria-label={t(lang, "speedAudio")}
        className="min-h-9 rounded-md px-2 font-semibold underline decoration-1 underline-offset-4"
      >
        {speed}x
      </button>
    </div>
  );
}

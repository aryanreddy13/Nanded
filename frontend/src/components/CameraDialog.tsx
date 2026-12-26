import { useEffect, useRef, useState } from "react";
import type { Lang } from "../api/client";
import { t } from "../i18n";
import { Icon } from "./Icon";

/** True when this page can show the camera itself. Phones use their own camera app, which is better at it. */
export const hasPageCamera = () =>
  Boolean(navigator.mediaDevices?.getUserMedia) && !window.matchMedia?.("(pointer: coarse)").matches;

/** Live camera picture with one button to take it. Nothing leaves the page until the citizen presses that button. */
export function CameraDialog({ lang, onPhoto, onClose, onDenied }: { lang: Lang; onPhoto: (photo: File) => void; onClose: () => void; onDenied?: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [state, setState] = useState<"opening" | "ready" | "failed">("opening");

  // Browsers report a 2 pixel wide picture until the camera sends its first image.
  function showing() {
    if ((video.current?.videoWidth ?? 0) > 2) setState("ready");
  }

  useEffect(() => {
    let stream: MediaStream | null = null;
    let closed = false;
    const stop = () => stream?.getTracks().forEach((track) => track.stop());
    dialog.current?.showModal();
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } }, audio: false });
        if (closed || !video.current) return stop();
        video.current.srcObject = stream;
        await video.current.play();
        if (!closed) showing();
      } catch {
        stop();
        if (!closed) { setState("failed"); onDenied?.(); }
      }
    })();
    return () => { closed = true; stop(); };
  }, []);

  function take() {
    const v = video.current;
    if (!v || v.videoWidth <= 2) return;
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")?.drawImage(v, 0, 0);
    canvas.toBlob((blob) => (blob ? onPhoto(new File([blob], "photo.jpg", { type: "image/jpeg" })) : setState("failed")), "image/jpeg", 0.9);
  }

  return (
    <dialog ref={dialog} lang={lang} aria-label={t(lang, "takePhoto")} onCancel={(e) => { e.preventDefault(); onClose(); }}
      className="m-auto w-[min(40rem,calc(100vw-2rem))] rounded-2xl bg-white p-4 text-ink backdrop:bg-road-deep/60">
      {state === "failed"
        ? <p role="alert" className="py-6 text-[1.125rem] font-medium">{t(lang, "cameraFailed")}</p>
        : <video ref={video} onResize={showing} muted playsInline className="aspect-[4/3] w-full rounded-xl bg-road-deep object-contain" />}
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        <button type="button" className="btn btn-quiet" onClick={onClose}>{t(lang, "cancel")}</button>
        {state !== "failed" && (
          <button type="button" className="btn btn-primary" disabled={state !== "ready"} onClick={take}>
            <Icon name="camera" />{t(lang, "usePicture")}
          </button>
        )}
      </div>
    </dialog>
  );
}

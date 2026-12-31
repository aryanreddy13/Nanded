let ctx: AudioContext | null = null;

/** Two short tones. A browser stays silent until the page has been clicked once; then the sound waits for that click. */
export function beep(): void {
  if (typeof AudioContext === "undefined") return;
  ctx ??= new AudioContext();
  const audio = ctx;
  const play = () => {
    for (const [at, pitch] of [[0, 880], [0.22, 1175]]) {
      const tone = audio.createOscillator(), level = audio.createGain();
      const from = audio.currentTime + at;
      tone.frequency.value = pitch;
      level.gain.setValueAtTime(0.0001, from);
      level.gain.exponentialRampToValueAtTime(0.35, from + 0.02);
      level.gain.exponentialRampToValueAtTime(0.0001, from + 0.2);
      tone.connect(level).connect(audio.destination);
      tone.start(from);
      tone.stop(from + 0.21);
    }
  };
  if (audio.state === "running") return play();
  void audio.resume().then(() => { if (audio.state === "running") play(); });
  window.addEventListener("pointerdown", () => void audio.resume(), { once: true });
}

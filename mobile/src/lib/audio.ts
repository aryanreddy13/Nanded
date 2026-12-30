import { RecordingPresets, createAudioPlayer, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder, type AudioPlayer } from "expo-audio";
import { File, Paths } from "expo-file-system";
import { useState } from "react";
import { Platform } from "react-native";
import { BASE } from "./api";

/** A spoken reply: a path on the server, or MP3 data as base64. */
export type Sound = { url: string } | { b64: string };

let player: AudioPlayer | null = null;
let turn = 0;

export function hush() {
  turn += 1;
  player?.remove();
  player = null;
}

/** Plays one reply at a time. The file is saved first: iPhones do not play it straight from the server. */
export async function play(sound: Sound): Promise<void> {
  hush();
  const mine = turn;
  let source: string;
  if (Platform.OS === "web") {
    source = "url" in sound ? BASE + sound.url : `data:audio/mp3;base64,${sound.b64}`;
  } else {
    const file = new File(Paths.cache, `reply-${mine % 4}.mp3`);
    if ("b64" in sound) await file.write(sound.b64, { encoding: "base64" });
    else await file.write(new Uint8Array(await (await fetch(BASE + sound.url)).arrayBuffer()));
    source = file.uri;
  }
  if (mine !== turn) return;
  player = createAudioPlayer(source);
  player.play();
}

let bell: AudioPlayer | null = null;
/** Two short tones for new work, as on the website. Made here, so there is no sound file to load. */
export async function beep(): Promise<void> {
  const rate = 8000, n = Math.round(rate * 0.44), b = new Uint8Array(44 + n);
  const text = (at: number, v: string) => { for (let i = 0; i < v.length; i++) b[at + i] = v.charCodeAt(i); };
  const num = (at: number, v: number, size: number) => { for (let i = 0; i < size; i++) b[at + i] = (v >> (8 * i)) & 255; };
  text(0, "RIFF"); num(4, 36 + n, 4); text(8, "WAVEfmt "); num(16, 16, 4); num(20, 1, 2); num(22, 1, 2); num(24, rate, 4); num(28, rate, 4); num(32, 1, 2); num(34, 8, 2); text(36, "data"); num(40, n, 4);
  for (let i = 0; i < n; i++) {
    const at = (i / rate) % 0.22;
    b[44 + i] = 128 + Math.round(70 * Math.max(0, 1 - at / 0.2) * Math.sin(2 * Math.PI * (i / rate < 0.22 ? 880 : 1175) * at));
  }
  let uri: string;
  if (Platform.OS === "web") uri = `data:audio/wav;base64,${btoa(String.fromCharCode(...b))}`;
  else { const file = new File(Paths.cache, "new-work.wav"); await file.write(b); uri = file.uri; }
  bell?.remove();
  bell = createAudioPlayer(uri);
  bell.play();
}

const SPEECH = { ...RecordingPresets.HIGH_QUALITY, sampleRate: 16000, numberOfChannels: 1, bitRate: 48000 };

/** Press once to record, again to stop. `toggle` returns the recording when it stops, and throws without a microphone. */
export function useVoice() {
  const recorder = useAudioRecorder(SPEECH);
  const [recording, setRecording] = useState(false);

  async function toggle(): Promise<string | null> {
    if (recording) {
      setRecording(false);
      await recorder.stop();
      await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true });
      return recorder.uri;
    }
    hush();
    if (!(await requestRecordingPermissionsAsync()).granted) throw new Error("microphone not allowed");
    await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
    await recorder.prepareToRecordAsync();
    recorder.record();
    setRecording(true);
    return null;
  }
  return { recording, toggle };
}

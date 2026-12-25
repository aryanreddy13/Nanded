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

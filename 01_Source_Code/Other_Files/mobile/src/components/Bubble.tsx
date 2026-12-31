import Ionicons from "@expo/vector-icons/Ionicons";
import { Image, Pressable, View } from "react-native";
import { play, type Sound } from "../lib/audio";
import { t, type Key, type Lang } from "../lib/i18n";
import type { Said } from "../lib/api";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { T } from "./ui";

export interface Msg { from: "citizen" | "assistant"; text: string; image?: string; photoMeta?: string; voice?: boolean; sound?: Sound | null;
  /** How the line is said in another language: a sentence the server knows, a text of this app, or a category or place. */
  ref_?: string; key_?: Key; id?: string;
  /** The citizen's own words, as said. */
  words?: string }
/** What a tapped answer shows in the conversation. */
export type Shown = Pick<Msg, "text" | "key_" | "id">;

/** The conversation in another language. */
export const saidIn = (lang: Lang, all: Msg[], said: Partial<Said>): Msg[] => all.map((m) => {
  const again = m.ref_ ? said.replies?.[m.ref_] : undefined;
  if (again) return { ...m, text: again.text, sound: m.sound && { url: again.audio_url } };
  if (m.key_) return { ...m, text: t(lang, m.key_) };
  if (m.id) return { ...m, text: said.labels?.[m.id] ?? m.text };
  return m.words ? { ...m, text: said.words?.[m.words] ?? m.words } : m;
});

/** One line of the conversation; spoken replies can be heard again. */
export function Bubble({ from, text, image, photoMeta, voice, sound }: Msg) {
  const [lang] = useLang();
  if (from === "citizen") {
    return (
      <View style={{ alignSelf: "flex-end", maxWidth: "85%", backgroundColor: color.road, borderRadius: 18, padding: 14, gap: 8 }}>
        {image && <Image source={{ uri: image }} accessibilityLabel={t(lang, "yourPhoto")} style={{ width: 220, height: 165, borderRadius: 10 }} />}
        {!!photoMeta && <T size={13} tone={color.white}>{photoMeta}</T>}
        {!!text && (
          <View style={{ flexDirection: "row", gap: 8 }}>
            {voice && <Ionicons name="mic" size={18} color={color.white} style={{ marginTop: 3 }} />}
            <T tone={color.white} style={{ flexShrink: 1 }}>{text}</T>
          </View>
        )}
      </View>
    );
  }
  return (
    <View style={{ gap: 6, maxWidth: "92%" }}>
      <T size={19}>{text}</T>
      {sound && (
        <Pressable accessibilityRole="button" accessibilityLabel={t(lang, "playAudio")} hitSlop={6} onPress={() => { play(sound).catch(() => {}); }}
          style={{ flexDirection: "row", alignItems: "center", gap: 6, alignSelf: "flex-start", minHeight: 36 }}>
          <Ionicons name="volume-high-outline" size={20} color={color.road} />
          <T size={15} weight="semibold" tone={color.road}>{t(lang, "playAudio")}</T>
        </Pressable>
      )}
    </View>
  );
}

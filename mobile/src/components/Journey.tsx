import { View } from "react-native";
import { t, type Key } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { Car } from "./Road";
import { mark, T } from "./ui";

const DEVANAGARI = ["०", "१", "२", "३", "४"];

/** Below the opening screen, as on the website: the four stages of a complaint, and what a citizen can count on. */
export function Journey() {
  const [lang] = useLang();
  const say = (k: string) => t(lang, k as Key);
  return (
    <View>
      <View style={{ paddingHorizontal: 20, paddingTop: 16, backgroundColor: color.roadTint }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><Car width={128} /></View>
      <View style={{ backgroundColor: color.roadDeep, borderTopWidth: 8, borderColor: color.road, padding: 20, paddingVertical: 28, gap: 22 }}>
        {[1, 2, 3, 4].map((n) => (
          <View key={n} style={{ flexDirection: "row", gap: 16 }}>
            <View style={{ width: 46, height: 56, borderTopLeftRadius: 23, borderTopRightRadius: 23, borderBottomLeftRadius: 4, borderBottomRightRadius: 4, overflow: "hidden", backgroundColor: color.white }}>
              <View style={{ height: 17, backgroundColor: color.marigold }} />
              <T weight="bold" size={20} style={{ textAlign: "center", marginTop: 4 }}>{lang === "en" ? n : DEVANAGARI[n]}</T>
            </View>
            <View style={{ flex: 1 }}>
              <T weight="bold" size={20} tone={color.white}>{say(`step${n}`)}</T>
              <T tone="#cfe3da">{say(`step${n}d`)}</T>
            </View>
          </View>
        ))}
      </View>
      <View style={{ backgroundColor: color.ground, padding: 20, paddingTop: 32, paddingBottom: 40, gap: 16 }}>
        <T accessibilityRole="header" weight="bold" size={28} style={mark}>{t(lang, "promiseTitle")}</T>
        {[1, 2, 3].map((n) => (
          <View key={n} style={{ borderTopWidth: 1, borderColor: color.line, paddingTop: 14 }}>
            <T weight="semibold" size={20}>{say(`promise${n}`)}</T>
            <T tone={color.soft}>{say(`promise${n}d`)}</T>
          </View>
        ))}
      </View>
    </View>
  );
}

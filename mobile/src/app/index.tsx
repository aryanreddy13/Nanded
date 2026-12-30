import Ionicons from "@expo/vector-icons/Ionicons";
import { router } from "expo-router";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";
import { EmergencyLine } from "../components/Login";
import { AskSevak, Button, Header, T, type IconName } from "../components/ui";
import { t, type Key } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";

const ACTIONS: { to: "/track" | "/call"; icon: IconName; title: Key; note: Key }[] = [
  { to: "/track", icon: "search", title: "homeTrack", note: "homeTrackNote" },
  { to: "/track", icon: "notifications-outline", title: "homeRemind", note: "homeRemindNote" },
  { to: "/call", icon: "call-outline", title: "homeCall", note: "homeCallNote" },
];

/** The front door, as on the website: what a citizen can do here, and who to call in an emergency. */
export default function Home() {
  const [lang] = useLang();
  return (
    <View style={{ flex: 1 }}>
      <Header picker />
      <ScrollView contentContainerStyle={{ padding: 20, paddingTop: 36, paddingBottom: 96, gap: 32 }}>
        <View style={{ gap: 14 }}>
          <T accessibilityRole="header" weight="bold" size={42} style={{ lineHeight: lang === "en" ? 46 : 56 }}>{t(lang, "homeTitle")}</T>
          <T size={19} tone={color.soft}>{t(lang, "homeSub")}</T>
          <Button kind="act" icon="create-outline" label={t(lang, "homePost")} style={{ minHeight: 58, alignSelf: "flex-start", marginTop: 8 }} onPress={() => router.navigate("/register")} />
        </View>
        <View style={s.list}>
          {ACTIONS.map((a, i) => (
            <Pressable key={a.title} accessibilityRole="button" accessibilityLabel={t(lang, a.title)} onPress={() => router.navigate(a.to)}
              style={({ pressed }) => [s.item, i > 0 && s.line, pressed && { backgroundColor: color.roadTint }]}>
              <Ionicons name={a.icon} size={26} color={color.road} />
              <View style={{ flex: 1 }}>
                <T weight="semibold" size={19}>{t(lang, a.title)}</T>
                <T tone={color.soft}>{t(lang, a.note)}</T>
              </View>
            </Pressable>
          ))}
        </View>
        <EmergencyLine />
        <Button kind="quiet" icon="shield-checkmark-outline" label={t(lang, "officerHome")} onPress={() => router.navigate("/officer")} />
      </ScrollView>
      <AskSevak />
    </View>
  );
}

const s = StyleSheet.create({
  list: { backgroundColor: color.white, borderRadius: 14, overflow: "hidden" },
  item: { flexDirection: "row", alignItems: "center", gap: 16, paddingHorizontal: 18, paddingVertical: 18 },
  line: { borderTopWidth: 1, borderColor: color.line },
});

import Ionicons from "@expo/vector-icons/Ionicons";
import { router } from "expo-router";
import { Linking, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { WHATSAPP_URL } from "../../../frontend/src/utils/callback";
import { EmergencyLine } from "../components/Login";
import { NearbyIncidents } from "../components/NearbyIncidents";
import { AskSevak, Band, Button, Header, T, type IconName } from "../components/ui";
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
  const openWhatsApp = () => { Linking.openURL(WHATSAPP_URL).catch(() => {}); };
  return (
    <View style={{ flex: 1 }}>
      <Header />
      <ScrollView contentContainerStyle={{ paddingBottom: 96 }}>
        <Band>
          <T accessibilityRole="header" tone={color.marigold} weight="bold" size={42} style={{ lineHeight: lang === "en" ? 46 : 56 }}>{t(lang, "homeTitle")}</T>
          <T size={19} tone={color.white}>{t(lang, "homeSub")}</T>
          <Button kind="act" icon="create-outline" label={t(lang, "homePost")} style={{ minHeight: 58, alignSelf: "flex-start", marginTop: 8 }} onPress={() => router.navigate("/register")} />
        </Band>
        <View style={{ padding: 20, gap: 28 }}>
        <NearbyIncidents lang={lang} />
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
          <Pressable accessibilityRole="button" accessibilityLabel={t(lang, "waChat")} onPress={openWhatsApp}
            style={({ pressed }) => [s.item, s.line, pressed && { backgroundColor: color.roadTint }]}>
            <Ionicons name="logo-whatsapp" size={26} color={color.road} />
            <View style={{ flex: 1 }}>
              <T weight="semibold" size={19}>{t(lang, "waChat")}</T>
              <T tone={color.soft}>{t(lang, "waNote")}</T>
            </View>
          </Pressable>
        </View>
        <EmergencyLine />
        </View>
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

import { AnekDevanagari_400Regular, AnekDevanagari_600SemiBold, AnekDevanagari_700Bold } from "@expo-google-fonts/anek-devanagari";
import Ionicons from "@expo/vector-icons/Ionicons";
import { useFonts } from "expo-font";
import { Tabs } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { useEffect, useState } from "react";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { IconName } from "../components/ui";
import { citizen } from "../lib/citizen";
import { officer } from "../lib/officer";
import { t, type Key } from "../lib/i18n";
import { LangProvider, useLang } from "../lib/lang";
import { color, font } from "../lib/theme";

void SplashScreen.preventAutoHideAsync();

const TABS: [string, Key, IconName][] = [
  ["register", "navRegister", "create-outline"],
  ["track", "navTrack", "search"],
  ["call", "navSeva", "call-outline"],
];
/** Reached from the name at the top and from the round button. */
const OTHERS = ["index", "sevak"];

function Screens() {
  const [lang] = useLang();
  const insets = useSafeAreaInsets();
  return (
    <Tabs screenOptions={{
      headerShown: false, sceneStyle: { backgroundColor: color.ground }, tabBarHideOnKeyboard: true,
      tabBarActiveTintColor: color.road, tabBarInactiveTintColor: color.soft, tabBarLabelStyle: { fontFamily: font.semibold, fontSize: 13, lineHeight: 18 }, tabBarStyle: { height: 62 + insets.bottom, paddingTop: 4 },
    }}>
      {TABS.map(([name, label, icon]) => (
        <Tabs.Screen key={name} name={name} options={{ title: t(lang, label), tabBarIcon: ({ focused, size }) => <Ionicons name={icon} size={size} color={focused ? color.road : color.soft} /> }} />
      ))}
      <Tabs.Screen name="officer" options={{ title: t(lang, "officerTab"), tabBarIcon: ({ focused, size }) => <Ionicons name="shield-checkmark-outline" size={size} color={focused ? color.road : color.soft} /> }} />
      {OTHERS.map((name) => <Tabs.Screen key={name} name={name} options={{ href: null }} />)}
    </Tabs>
  );
}

export default function Layout() {
  const [ready, failed] = useFonts({ [font.regular]: AnekDevanagari_400Regular, [font.semibold]: AnekDevanagari_600SemiBold, [font.bold]: AnekDevanagari_700Bold });
  const [known, setKnown] = useState(false); // whether somebody is logged in
  useEffect(() => { void Promise.all([citizen.load(), officer.load()]).finally(() => setKnown(true)); }, []);
  const open = known && (ready || Boolean(failed));
  useEffect(() => { if (open) void SplashScreen.hideAsync(); }, [open]);
  if (!open) return null;
  return <LangProvider><StatusBar style="dark" /><Screens /></LangProvider>;
}
